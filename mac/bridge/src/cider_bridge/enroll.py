"""One-time enrolment of passkeys, driven from the Mac (the trust root)."""
from __future__ import annotations

import hashlib
import json
import secrets
import time
from pathlib import Path
from urllib.parse import urlparse

from webauthn import verify_registration_response
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.cose import COSEAlgorithmIdentifier

from . import approvals_log
from .trust import TrustStore, _read, _write
from .trust import SpentStore
from .verify import ApprovalRejected, verify_approval

ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"


class EnrollmentError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _h(code: str) -> str:
    return hashlib.sha256(code.strip().upper().encode()).hexdigest()


class EnrollmentSessions:
    """File-backed so the `cider-bridgectl enroll` CLI and the running bridge share state."""

    def __init__(self, trust: TrustStore, path, *, origin: str, rp_id: str,
                 clock=time.time, ttl: int = 600, max_attempts: int = 5):
        self.trust, self.path = trust, Path(path)
        self.origin, self.rp_id, self.clock, self.ttl, self.max_attempts = origin, rp_id, clock, ttl, max_attempts

    def _load(self) -> dict:
        d = _read(self.path, {})
        d.setdefault("pending", {}); d.setdefault("failures", 0); d.setdefault("locked_until", 0)
        return d

    def create(self, label: str) -> str:
        d = self._load()
        now = self.clock()
        d["pending"] = {k: v for k, v in d["pending"].items() if v["expires_at"] > now}
        raw = "".join(secrets.choice(ALPHABET) for _ in range(8))
        d["pending"][_h(raw)] = {"label": label, "expires_at": now + self.ttl}
        _write(self.path, d)
        return f"{raw[:4]}-{raw[4:]}"

    def _take(self, code: str, d: dict) -> tuple[str, dict]:
        now = self.clock()
        if d["locked_until"] > now:
            raise EnrollmentError("locked")
        key = _h(code.replace("-", ""))
        entry = d["pending"].get(key)
        if entry is None:
            d["failures"] += 1
            if d["failures"] >= self.max_attempts:
                d["locked_until"], d["failures"] = now + 600, 0
            _write(self.path, d)
            raise EnrollmentError("bad_code")
        if entry["expires_at"] <= now:
            del d["pending"][key]
            _write(self.path, d)
            raise EnrollmentError("expired")
        return key, entry

    def begin(self, code: str) -> dict:
        d = self._load()
        key, entry = self._take(code, d)
        challenge = secrets.token_bytes(32)
        entry["challenge"] = bytes_to_base64url(challenge)
        _write(self.path, d)
        return {
            "challenge": entry["challenge"],
            "rp": {"id": self.rp_id, "name": "Cider Press"},
            "user": {"id": bytes_to_base64url(secrets.token_bytes(16)), "name": entry["label"],
                     "displayName": entry["label"]},
            "pubKeyCredParams": [{"type": "public-key", "alg": -7}],
            "authenticatorSelection": {"residentKey": "preferred", "userVerification": "required"},
            "attestation": "none", "timeout": 120000,
        }

    def finish(self, code: str, credential: dict) -> dict:
        d = self._load()
        key, entry = self._take(code, d)
        if "challenge" not in entry:
            raise EnrollmentError("malformed")
        try:
            v = verify_registration_response(
                credential=credential, expected_challenge=base64url_to_bytes(entry["challenge"]),
                expected_rp_id=self.rp_id, expected_origin=self.origin, require_user_verification=True,
                supported_pub_key_algs=[COSEAlgorithmIdentifier.ECDSA_SHA_256])
            self.trust.add(bytes_to_base64url(v.credential_id), bytes_to_base64url(v.credential_public_key),
                           entry["label"], self.clock())
        except ValueError as e:  # duplicate label/credential
            raise EnrollmentError("malformed") from e
        except Exception as e:
            raise EnrollmentError("malformed") from e
        del d["pending"][key]
        _write(self.path, d)
        return {"label": entry["label"], "credential_id": bytes_to_base64url(v.credential_id)}


def make_enroll_tools(cfg, *, clock=time.time):
    trust = TrustStore(cfg.trust_path)
    rp_id = urlparse(cfg.origin).hostname or ""
    sessions = EnrollmentSessions(trust, Path(cfg.trust_path).with_name("enroll.json"),
                                  origin=cfg.origin, rp_id=rp_id, clock=clock)

    def _guard(fn):
        def run(*a):
            if not cfg.origin:
                return {"status": "error", "reason": "malformed"}
            try:
                return {"status": "ok", **fn(*a)}
            except EnrollmentError as e:
                return {"status": "error", "reason": e.reason}
        return run

    begin, finish = _guard(lambda code: {"options": sessions.begin(code)}), _guard(sessions.finish)

    def enroll_begin(code: str) -> dict:
        """INTERNAL: start passkey enrolment with a one-time code shown on the Mac."""
        return begin(code)

    def enroll_finish(code: str, credential: dict) -> dict:
        """INTERNAL: finish passkey enrolment."""
        return finish(code, credential)

    spent = SpentStore(cfg.spent_path, clock=clock)

    def remove_device(request: dict, assertion: dict) -> dict:
        """INTERNAL: remove an enrolled device, signed by a different enrolled device."""
        try:
            if not cfg.origin or not isinstance(request, dict) or request.get("tool") != "remove_device":
                raise ApprovalRejected("malformed")
            label = (request.get("args") or {}).get("label")
            v = verify_approval(request, assertion, trust, spent, origin=cfg.origin, rp_id=rp_id, now=clock())
            if not isinstance(label, str) or v.label == label or not any(x["label"] == label for x in trust.list()):
                raise ApprovalRejected("malformed")
        except ApprovalRejected as e:
            approvals_log.write(cfg.audit_path, {"time": clock(), "tool": "remove_device", "outcome": f"rejected:{e.reason}"})
            return {"status": "rejected", "reason": e.reason}
        trust.remove(label)
        approvals_log.write(cfg.audit_path, {"time": clock(), "tool": "remove_device", "label": v.label,
                                             "recipient": label, "outcome": "removed"})
        return {"status": "removed", "label": label}

    return enroll_begin, enroll_finish, remove_device
