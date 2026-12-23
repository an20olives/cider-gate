"""The signed approval request R and the challenge a passkey signs over it.

Pi copy of the Mac module; both are checked against shared/challenge_vectors.json.
"""
from __future__ import annotations

import hashlib
import json

FIELDS = frozenset({"approval_id", "kind", "tool", "args", "expires_at", "nonce"})


def canonical_json(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def validate_request(request: dict) -> None:
    if not isinstance(request, dict) or set(request) != FIELDS:
        raise ValueError("request must have exactly the fields " + ", ".join(sorted(FIELDS)))
    for f in ("approval_id", "kind", "tool", "nonce"):
        if not isinstance(request[f], str) or not request[f]:
            raise ValueError(f"{f} must be a non-empty string")
    if not isinstance(request["args"], dict):
        raise ValueError("args must be an object")
    if isinstance(request["expires_at"], bool) or not isinstance(request["expires_at"], (int, float)):
        raise ValueError("expires_at must be a number")


def challenge_for(request: dict) -> bytes:
    return hashlib.sha256(canonical_json(request)).digest()


def fingerprint(request: dict) -> str:
    h = challenge_for(request).hex()[:8].upper()
    return f"{h[:4]}-{h[4:]}"


def build_request(approval_id: str, kind: str, tool: str, args: dict, now: float, ttl: int) -> dict:
    import secrets
    return {"approval_id": approval_id, "kind": kind, "tool": tool, "args": args,
            "expires_at": int(now + ttl), "nonce": secrets.token_urlsafe(16)}
