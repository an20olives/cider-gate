import pytest
from fastmcp.exceptions import ToolError

from cider_gateway.approval_request import challenge_for
from cider_gateway.approvals import Approvals
from cider_gateway.store import Store


class Push:
    def __init__(self):
        self.ids, self.boom = [], False

    async def notify_all(self, aid):
        if self.boom:
            raise RuntimeError("push down")
        self.ids.append(aid)


class Rig:
    def __init__(self, tmp_path, **kw):
        self.t = 1000.0
        self.sent, self.calls, self.mac_error, self.mac_reply = [], [], None, {"status": "sent"}
        self.store = Store(tmp_path / "a.db")
        self.push = Push()

        async def call_mac(tool, args):
            if self.mac_error:
                raise self.mac_error
            self.calls.append((tool, args))
            return self.mac_reply

        self.ap = Approvals(self.store, call_mac, lambda title, msg, click=None: self.sent.append((title, msg, click)),
                            push=self.push, clock=lambda: self.t, **kw)

    async def req(self, to="Mia", body="Running 10 min late", kind="messages"):
        return await self.ap.request(kind, {"to": to, "body": body}, "messages_send_raw", {"handle": to, "text": body})


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


async def test_request_creates_row_pushes_and_ntfy_has_no_link_or_recipient(rig, tmp_path):
    r = await rig.req(to="Secret Person")
    title, msg, click = rig.sent[0]
    assert r["status"] == "pending" and click is None
    assert "Secret Person" not in msg and "http" not in msg
    assert rig.push.ids == [r["id"]]
    assert "token" not in (tmp_path / "a.db").read_bytes().decode("latin1").lower().replace("token_hash", "")


async def test_push_failure_never_loses_the_request(rig):
    rig.push.boom = True
    r = await rig.req()
    assert rig.ap.status(r["id"])["status"] == "pending"


async def test_card_has_request_challenge_and_fingerprint(rig):
    r = await rig.req()
    c = rig.ap.card(r["id"])
    assert c["request"]["approval_id"] == r["id"] and c["request"]["expires_at"] == 1600
    assert c["fingerprint"].count("-") == 1 and c["status"] == "pending"
    import base64
    assert base64.urlsafe_b64decode(c["challenge"] + "==") == challenge_for(c["request"])
    assert rig.ap.card("nope") is None


async def test_signed_decision_sends_exactly_once_even_when_called_twice(rig):
    r = await rig.req()
    a = {"id": "cred"}
    first = await rig.ap.decide_signed(r["id"], a)
    second = await rig.ap.decide_signed(r["id"], a)
    assert first == {"status": "sent"} and second == {"status": "sent", "replayed": True}
    assert len(rig.calls) == 1
    tool, args = rig.calls[0]
    assert tool == "approved_send" and args["assertion"] == a
    assert args["request"] == rig.ap.card(r["id"])["request"]


async def test_concurrent_double_tap_sends_once(rig):
    import asyncio
    r = await rig.req()
    out = await asyncio.gather(rig.ap.decide_signed(r["id"], {}), rig.ap.decide_signed(r["id"], {}))
    assert len(rig.calls) == 1 and sorted(o["status"] for o in out) == ["sent", "sent"]


async def test_rejected_by_mac_stays_pending_and_can_retry(rig):
    r = await rig.req()
    rig.mac_reply = {"status": "rejected", "reason": "user_verification"}
    out = await rig.ap.decide_signed(r["id"], {})
    assert out["status"] == "pending" and out["rejected"] == "user_verification"
    rig.mac_reply = {"status": "sent"}
    assert (await rig.ap.decide_signed(r["id"], {}))["status"] == "sent"


async def test_expired_never_calls_the_mac(rig):
    r = await rig.req()
    rig.t += 601
    assert (await rig.ap.decide_signed(r["id"], {}))["status"] == "expired"
    assert rig.calls == [] and rig.ap.status(r["id"])["status"] == "expired"


async def test_deny_never_calls_the_mac_and_is_final(rig):
    r = await rig.req()
    assert rig.ap.deny(r["id"]) == {"status": "denied"}
    assert (await rig.ap.decide_signed(r["id"], {}))["status"] == "denied"
    assert rig.calls == []


async def test_mac_offline_stays_pending_other_error_fails(rig):
    r = await rig.req()
    rig.mac_error = ConnectionRefusedError()
    assert (await rig.ap.decide_signed(r["id"], {}))["status"] == "pending"
    rig.mac_error = RuntimeError("boom")
    out = await rig.ap.decide_signed(r["id"], {})
    assert out["status"] == "failed" and "Outcome unknown" in out["message"]


async def test_daily_limit(tmp_path):
    rig = Rig(tmp_path, daily_limit=2)
    await rig.req(); await rig.req()
    with pytest.raises(ToolError, match="Daily send limit"):
        await rig.req()


async def test_history_pending_and_record_outcome(rig):
    r = await rig.req()
    assert [p["id"] for p in rig.ap.pending()] == [r["id"]]
    assert rig.ap.record_outcome(r["id"], "sent") == {"status": "sent"}
    assert rig.ap.record_outcome(r["id"], "failed")["replayed"] is True
    assert rig.ap.history()[0]["status"] == "sent" and rig.ap.pending() == []


def test_store_devices_and_push(tmp_path):
    s = Store(tmp_path / "s.db")
    s.device_add("iphone", "c1", 1.0)
    assert s.device_list()[0]["label"] == "iphone"
    s.push_put("iphone", {"endpoint": "https://p/1", "keys": {}})
    assert s.push_list()[0]["subscription"]["endpoint"] == "https://p/1"
    s.push_drop("https://p/1")
    s.push_put("iphone", {"endpoint": "https://p/2", "keys": {}})
    s.device_remove("iphone")
    assert s.device_list() == [] and s.push_list() == []


async def test_browse_filters_search_and_pages(tmp_path):
    rig = Rig(tmp_path, daily_limit=100)
    ids = []
    for i in range(7):
        r = await rig.req(to=f"Person{i}", body=f"hello number {i} 100%")
        ids.append(r["id"])
        rig.t += 1
    await rig.ap.decide_signed(ids[0], {})
    rig.ap.deny(ids[1])
    rig.t += 700  # everything else expires
    r2 = await rig.req(to="Fresh")
    assert [i["id"] for i in rig.ap.pending()] == [r2["id"]]
    allh = rig.ap.browse()
    assert allh["total"] == 7 and all(i["status"] != "pending" for i in allh["items"])
    assert rig.ap.browse("sent")["total"] == 1 and rig.ap.browse("denied")["total"] == 1
    assert rig.ap.browse("expired")["total"] == 5 and rig.ap.browse("waiting")["total"] == 1
    assert rig.ap.browse(kind="mail")["total"] == 0 and rig.ap.browse(kind="messages")["total"] == 8
    assert rig.ap.browse(q="Person3")["total"] == 1 and rig.ap.browse(q="100%")["total"] == 7
    assert rig.ap.browse(q="%")["total"] == 7 and rig.ap.browse(q="no such text")["total"] == 0
    p = rig.ap.browse(per_page=3, page=3)
    assert p["pages"] == 3 and len(p["items"]) == 1 and p["page"] == 3
    assert rig.ap.browse(per_page=3, page=99)["page"] == 3  # clamped
