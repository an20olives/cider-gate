"""Web Push to enrolled devices. The payload carries only the approval id and fixed generic text."""
import asyncio
import json

TTL_S = 600


def vapid_subject(origin: str) -> str:
    """py_vapid accepts https subjects only without a port."""
    from urllib.parse import urlparse
    return f"https://{urlparse(origin).hostname}"
BODY = "Approve a send? Needs Tailscale"


class PushSender:
    def __init__(self, store, vapid_private_path, subject, send=None, ttl=TTL_S):
        self.store, self.key, self.subject, self.ttl = store, vapid_private_path, subject, ttl
        if send is None:
            from pywebpush import webpush
            send = webpush
        self._send = send

    def _deliver(self, sub, payload):
        self._send(subscription_info=sub, data=payload, vapid_private_key=self.key,
                   vapid_claims={"sub": self.subject}, ttl=self.ttl, headers={"Urgency": "high"})

    async def notify_all(self, approval_id):
        payload = json.dumps({"id": approval_id, "title": "Cider Press", "body": BODY})
        delivered = 0
        for item in self.store.push_list():
            sub = item["subscription"]
            try:
                await asyncio.to_thread(self._deliver, sub, payload)
                delivered += 1
            except Exception as e:
                status = getattr(getattr(e, "response", None), "status_code", None)
                if status in (404, 410):
                    self.store.push_drop(sub["endpoint"])
        return delivered


def ensure_vapid_key(path) -> None:
    """Create the VAPID signing key (PEM) at path if it does not exist yet."""
    import os
    from pathlib import Path

    from py_vapid import Vapid

    p = Path(path)
    if p.exists():
        return
    v = Vapid()
    v.generate_keys()
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    with os.fdopen(fd, "wb") as f:
        f.write(v.private_pem())


def vapid_public_key(path) -> str:
    """The applicationServerKey (base64url, uncompressed point) browsers need to subscribe."""
    import base64

    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid

    raw = Vapid.from_file(str(path)).public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
