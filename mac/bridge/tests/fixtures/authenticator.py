"""Software ES256 authenticator that produces WebAuthn JSON for tests."""
from __future__ import annotations

import hashlib
import json
import os
import struct

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from webauthn.helpers import bytes_to_base64url


def _b64(b: bytes) -> str:
    return bytes_to_base64url(b)


class TestAuthenticator:
    __test__ = False

    def __init__(self, origin: str, rp_id: str):
        self.origin, self.rp_id = origin, rp_id
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cred_raw = os.urandom(16)
        self.credential_id = _b64(self.cred_raw)
        n = self.key.public_key().public_numbers()
        cose = {1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")}
        self.cose = cbor2.dumps(cose)
        self.public_key_b64 = _b64(self.cose)

    def _client(self, kind, challenge, origin):
        return json.dumps({"type": kind, "challenge": _b64(challenge), "origin": origin or self.origin,
                           "crossOrigin": False}).encode()

    def register(self, challenge: bytes, *, origin: str | None = None) -> dict:
        rp_hash = hashlib.sha256(self.rp_id.encode()).digest()
        att = rp_hash + bytes([0x45]) + struct.pack(">I", 0) + b"\0" * 16 \
            + struct.pack(">H", len(self.cred_raw)) + self.cred_raw + self.cose
        obj = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": att})
        return {"id": self.credential_id, "rawId": self.credential_id, "type": "public-key",
                "response": {"clientDataJSON": _b64(self._client("webauthn.create", challenge, origin)),
                             "attestationObject": _b64(obj)}}

    def sign(self, challenge: bytes, *, uv: bool = True, kind: str = "webauthn.get",
             origin: str | None = None, rp_id: str | None = None) -> dict:
        rp_hash = hashlib.sha256((rp_id or self.rp_id).encode()).digest()
        flags = 0x01 | (0x04 if uv else 0)
        auth = rp_hash + bytes([flags]) + struct.pack(">I", 0)
        client = self._client(kind, challenge, origin)
        sig = self.key.sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": self.credential_id, "rawId": self.credential_id, "type": "public-key",
                "response": {"clientDataJSON": _b64(client), "authenticatorData": _b64(auth),
                             "signature": _b64(sig), "userHandle": None}}
