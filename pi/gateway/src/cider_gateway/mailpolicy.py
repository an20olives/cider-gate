"""Validation for outgoing mail: strict, no header injection, small recipient list."""
import re

ADDR = re.compile(r"^[^\s@<>,;\"']+@[^\s@<>,;\"']+\.[^\s@<>,;\"']+$")
MAX_RECIPIENTS, MAX_SUBJECT, MAX_BODY = 10, 200, 20_000


def with_signature(body: str, sender: str = "main", personal=None) -> str:
    """Append the configured signature for this sender (SMTP sends bypass Mail.app, so it is added here)."""
    sig = (getattr(personal, "signatures", None) or {}).get(sender)
    return f"{body.rstrip()}\n\n{sig}" if sig else body


def _addrs(items, label):
    out = []
    for raw in items or []:
        a = (raw or "").strip().lower()
        if not ADDR.match(a):
            raise ValueError(f"invalid {label} address")
        out.append(a)
    return out


def validate_send(to, cc, subject, body) -> dict:
    to, cc = _addrs(to, "recipient"), _addrs(cc, "cc")
    if not to or len(to) + len(cc) > MAX_RECIPIENTS:
        raise ValueError(f"1 to {MAX_RECIPIENTS} recipients required")
    subject = (subject or "").strip()
    if not subject or len(subject) > MAX_SUBJECT or "\n" in subject or "\r" in subject:
        raise ValueError("subject must be 1-200 characters on one line")
    if not (body or "").strip() or len(body) > MAX_BODY:
        raise ValueError(f"body must be 1-{MAX_BODY} characters")
    return {"to": to, "cc": cc or None, "subject": subject, "body": body}
