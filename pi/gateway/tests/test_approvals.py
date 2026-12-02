import httpx
import pytest
from fastmcp.exceptions import ToolError

from cider_gateway.approvals import Approvals
from cider_gateway.store import Store


class Rig:
    def __init__(self, tmp_path, **kw):
        self.t = 1000.0
        self.sent, self.calls, self.mac_error = [], [], None
        self.store = Store(tmp_path / "a.db")

        async def call_mac(tool, args):
            if self.mac_error:
                raise self.mac_error
            self.calls.append((tool, args))
            return {"ok": True}

        self.ap = Approvals(self.store, call_mac, lambda title, msg, click=None: self.sent.append((title, msg, click)),
                            public_url="https://pi.example.ts.net", clock=lambda: self.t, **kw)

    async def req(self, to="Mia", body="Running 10 min late", kind="messages"):
        return await self.ap.request(kind, {"to": to, "body": body}, "send_message", {"to": to, "body": body})

    def token(self):
        return self.sent[-1][2].split("t=")[1]


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


async def test_request_notifies_phone_with_recipient_only_and_link(rig):
    r = await rig.req()
    title, msg, click = rig.sent[0]
    assert r["status"] == "pending" and "Mia" in msg
    assert "Running 10 min late" not in msg  # message text never leaves the Pi via the push service
    assert click.startswith(f"https://pi.example.ts.net/approve/{r['id']}?t=")


async def test_token_is_never_stored_in_plaintext(rig, tmp_path):
    await rig.req()
    tok = rig.token()
    assert tok not in (tmp_path / "a.db").read_bytes().decode("latin1")


async def test_page_view_executes_nothing_and_escapes_html(rig):
    r = await rig.req(body="<script>alert(1)</script>")
    html = rig.ap.page(r["id"], rig.token())
    assert "&lt;script&gt;" in html and "<script>alert" not in html
    assert rig.calls == []


async def test_approve_executes_exactly_once(rig):
    r = await rig.req()
    out = await rig.ap.decide(r["id"], rig.token(), True)
    assert rig.calls == [("send_message", {"to": "Mia", "body": "Running 10 min late"})]
    assert out["status"] == "sent"
    again = await rig.ap.decide(r["id"], rig.token(), True)  # replay
    assert len(rig.calls) == 1 and again["status"] == "sent" and again.get("replayed") is True


async def test_wrong_token_rejected(rig):
    r = await rig.req()
    out = await rig.ap.decide(r["id"], "nope", True)
    assert out["status"] == "rejected" and rig.calls == []


async def test_expired_request_not_executed(rig):
    r = await rig.req()
    rig.t += 601
    out = await rig.ap.decide(r["id"], rig.token(), True)
    assert out["status"] == "expired" and rig.calls == []


async def test_deny_never_executes(rig):
    r = await rig.req()
    out = await rig.ap.decide(r["id"], rig.token(), False)
    assert out["status"] == "denied" and rig.calls == []
    assert (await rig.ap.decide(r["id"], rig.token(), True))["status"] == "denied"


async def test_daily_limit(tmp_path):
    rig = Rig(tmp_path, daily_limit=2)
    for _ in range(2):
        r = await rig.req()
        await rig.ap.decide(r["id"], rig.token(), True)
    with pytest.raises(ToolError) as e:
        await rig.req()
    assert "limit" in str(e.value).lower()
    rig.t += 86401
    await rig.req()  # next day is fine


async def test_mac_offline_at_approval_keeps_it_pending_then_succeeds(rig):
    r = await rig.req()
    rig.mac_error = httpx.ConnectError("down")
    out = await rig.ap.decide(r["id"], rig.token(), True)
    assert out["status"] == "pending" and "offline" in out["message"].lower() and rig.calls == []
    rig.mac_error = None
    assert (await rig.ap.decide(r["id"], rig.token(), True))["status"] == "sent"
    assert len(rig.calls) == 1


async def test_ambiguous_failure_is_failed_not_retried(rig):
    r = await rig.req()
    rig.mac_error = httpx.ReadTimeout("no reply")
    out = await rig.ap.decide(r["id"], rig.token(), True)
    assert out["status"] == "failed"
    rig.mac_error = None
    assert (await rig.ap.decide(r["id"], rig.token(), True))["status"] == "failed" and rig.calls == []


async def test_status_lookup_exposes_no_secrets(rig):
    r = await rig.req()
    s = rig.ap.status(r["id"])
    assert s["status"] == "pending" and "token" not in str(s).lower()
    assert rig.ap.status("does-not-exist")["status"] == "unknown"
