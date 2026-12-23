import json

from cider_gateway.push import BODY, PushSender
from cider_gateway.store import Store


class Gone(Exception):
    def __init__(self, code):
        self.response = type("R", (), {"status_code": code})()


def rig(tmp_path, send):
    s = Store(tmp_path / "p.db")
    return s, PushSender(s, "/key.pem", "https://pi.example.ts.net:10003", send=send)


async def test_payload_is_generic_and_options_set(tmp_path):
    calls = []
    s, p = rig(tmp_path, lambda **kw: calls.append(kw))
    s.push_put("iphone", {"endpoint": "https://push/1", "keys": {"p256dh": "a", "auth": "b"}})
    assert await p.notify_all("abc123") == 1
    kw = calls[0]
    assert json.loads(kw["data"]) == {"id": "abc123", "title": "Cider Press", "body": BODY}
    assert kw["ttl"] == 600 and kw["vapid_claims"] == {"sub": "https://pi.example.ts.net:10003"}
    assert kw["headers"]["Urgency"] == "high"


async def test_gone_subscription_dropped_others_still_sent(tmp_path):
    seen = []

    def send(**kw):
        if kw["subscription_info"]["endpoint"].endswith("old"):
            raise Gone(410)
        seen.append(kw["subscription_info"]["endpoint"])

    s, p = rig(tmp_path, send)
    s.push_put("a", {"endpoint": "https://push/old"})
    s.push_put("b", {"endpoint": "https://push/new"})
    assert await p.notify_all("x") == 1
    assert seen == ["https://push/new"]
    assert [i["subscription"]["endpoint"] for i in s.push_list()] == ["https://push/new"]


async def test_no_subscriptions_and_errors_never_propagate(tmp_path):
    s, p = rig(tmp_path, lambda **kw: (_ for _ in ()).throw(RuntimeError("down")))
    assert await p.notify_all("x") == 0
    s.push_put("a", {"endpoint": "https://push/1"})
    assert await p.notify_all("x") == 0
    assert len(s.push_list()) == 1  # a transient error keeps the subscription


def test_vapid_key_created_once_and_public_key_is_uncompressed_point(tmp_path):
    import base64
    import os
    import stat

    from cider_gateway.push import ensure_vapid_key, vapid_public_key
    p = tmp_path / "vapid_private"
    ensure_vapid_key(p)
    first = p.read_bytes()
    ensure_vapid_key(p)
    assert p.read_bytes() == first and stat.S_IMODE(os.stat(p).st_mode) == 0o640
    raw = base64.urlsafe_b64decode(vapid_public_key(p) + "==")
    assert len(raw) == 65 and raw[0] == 4


def test_vapid_subject_is_accepted_by_the_real_signer(tmp_path):
    from py_vapid import Vapid

    from cider_gateway.push import ensure_vapid_key, vapid_subject
    sub = vapid_subject("https://pi.example.ts.net:10003")
    assert sub == "https://pi.example.ts.net"
    p = tmp_path / "k"
    ensure_vapid_key(p)
    Vapid.from_file(str(p)).sign({"sub": sub, "aud": "https://web.push.apple.com"})  # raises on a bad subject
