"""Verify that a passkey signed exactly this approval request."""
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

from webauthn import verify_authentication_response
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url

from .approval_request import challenge_for, validate_request
from .trust import SpentStore, TrustStore


class ApprovalRejected(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class VerifiedApproval:
    credential_id: str
    label: str
    request_hash: str


def _parse(assertion: dict):
    import json
    try:
        resp = assertion["response"]
        client = json.loads(base64url_to_bytes(resp["clientDataJSON"]))
        auth = base64url_to_bytes(resp["authenticatorData"])
        base64url_to_bytes(resp["signature"])
        return assertion["id"], client, auth
    except Exception as e:
        raise ApprovalRejected("malformed") from e


def verify_approval(request: dict, assertion: dict, trust: TrustStore, spent: SpentStore, *,
                    origin: str, rp_id: str, now: float) -> VerifiedApproval:
    try:
        validate_request(request)
    except ValueError as e:
        raise ApprovalRejected("malformed") from e
    if not isinstance(assertion, dict):
        raise ApprovalRejected("malformed")
    cred_id, client, auth = _parse(assertion)
    entry = trust.get(cred_id) if isinstance(cred_id, str) else None
    if entry is None:
        raise ApprovalRejected("unknown_credential")
    if client.get("type") != "webauthn.get" or len(auth) < 37:
        raise ApprovalRejected("malformed")
    challenge = challenge_for(request)
    if not hmac.compare_digest(str(client.get("challenge", "")), bytes_to_base64url(challenge)):
        raise ApprovalRejected("challenge_mismatch")
    if client.get("origin") != origin:
        raise ApprovalRejected("origin")
    if auth[:32] != hashlib.sha256(rp_id.encode()).digest():
        raise ApprovalRejected("rp_id")
    if not (auth[32] & 0x01) or not (auth[32] & 0x04):
        raise ApprovalRejected("user_verification")
    if request["expires_at"] <= now:
        raise ApprovalRejected("expired")
    try:
        verify_authentication_response(
            credential=assertion, expected_challenge=challenge, expected_rp_id=rp_id,
            expected_origin=origin, credential_public_key=base64url_to_bytes(entry["public_key_b64"]),
            credential_current_sign_count=0, require_user_verification=True)
    except Exception as e:
        raise ApprovalRejected("bad_signature") from e
    # Replay marking is last, so a failed attempt never burns the request.
    if not spent.spend("id:" + request["approval_id"], request["expires_at"]) or \
            not spent.spend("nonce:" + request["nonce"], request["expires_at"]):
        raise ApprovalRejected("replayed")
    return VerifiedApproval(cred_id, entry["label"], challenge.hex())
