import sys
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from cider_bridge import messages_send
from cider_bridge.approval_request import challenge_for
from cider_bridge.approvals_log import tail
from cider_bridge.config import Config
from cider_bridge.gate import GATED_TOOLS, is_gated
from cider_bridge.server import build_proxy
from cider_bridge.trust import TrustStore
from tests.fixtures.authenticator import TestAuthenticator

FX = Path(__file__).parent / "fixtures"
ORIGIN = "https://pi.example.ts.net:10003"
RP = "pi.example.ts.net"


@pytest.fixture
def env(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(messages_send, "send_message", lambda h, t, runner=None: sent.append((h, t)) or {"ok": True})
    log = tmp_path / "mail.log"
    cfg = Config(host="", port=0, token="x" * 40, upstream=[sys.executable, str(FX / "echo_server.py")],
                 mail_upstream=[sys.executable, str(FX / "fake_mail.py"), str(log)], origin=ORIGIN,
                 trust_path=str(tmp_path / "p.json"), spent_path=str(tmp_path / "s.json"),
                 audit_path=str(tmp_path / "audit.jsonl"))
    auth = TestAuthenticator(ORIGIN, RP)
    return cfg, auth, log, sent


def arm(env):
    cfg, auth, *_ = env
    TrustStore(cfg.trust_path).add(auth.credential_id, auth.public_key_b64, "iphone", 1.0)


def req(**over):
    r = {"approval_id": "A1", "kind": "mail", "tool": "mail_send-email",
         "args": {"to": ["x@example.com"], "subject": "Hi", "body": "SECRET BODY"},
         "expires_at": 9_999_999_999, "nonce": "N1"}
    r.update(over)
    return r


def mail_calls(log):
    return log.read_text().splitlines() if log.exists() else []


GATED_CALLS = [
    ("mail_send-email", {"to": ["a@b.c"], "subject": "s", "body": "b"}),
    ("MAIL_SEND-EMAIL", {"to": ["a@b.c"], "subject": "s", "body": "b"}),
    ("mail_send_email", {"to": ["a@b.c"], "subject": "s", "body": "b"}),
    ("mail_reply-to-message", {"id": "1", "body": "b"}),
    ("mail_reply-to-message", {"id": "1", "body": "b", "send": True}),
    ("mail_forward-message", {"id": "1", "to": ["a@b.c"]}),
    ("mail_send-saved-draft", {"id": "1"}),
    ("mail_send-serial-email", {"rows": []}),
    ("mail_create-rule", {"name": "r"}),
    ("mail_enable-rule", {"name": "r"}),
    ("messages_send_raw", {"handle": "+1", "text": "t"}),
    ("shortcuts_run_gated", {"name": "Reset Weekly Sprint"}),
]


def test_is_gated_unit():
    assert is_gated("mail_reply-to-message", {"id": "1"})
    assert not is_gated("mail_reply-to-message", {"id": "1", "send": False})
    assert not is_gated("mail_create-draft", {})
    assert len(GATED_TOOLS) == 9


async def test_disarmed_allows_direct_calls(env):
    cfg, _, log, _ = env
    async with Client(build_proxy(cfg)) as c:
        await c.call_tool("mail_send-email", {"to": ["a@b.c"], "subject": "s", "body": "b"})
    assert mail_calls(log) == ["SENT to ['a@b.c']"]


@pytest.mark.parametrize("name,args", GATED_CALLS)
async def test_armed_refuses_direct_calls(env, name, args):
    arm(env)
    cfg, _, log, sent = env
    async with Client(build_proxy(cfg)) as c:
        with pytest.raises(ToolError, match="approved send"):
            await c.call_tool(name, args)
    assert mail_calls(log) == [] and sent == []


async def test_armed_allows_draft_reply_and_non_send_tools(env):
    arm(env)
    cfg, _, log, _ = env
    async with Client(build_proxy(cfg)) as c:
        await c.call_tool("mail_reply-to-message", {"id": "1", "body": "b", "send": False})
        await c.call_tool("mail_create-draft", {"to": ["a@b.c"], "subject": "s", "body": "b"})
    assert mail_calls(log) == ["REPLY send=False", "DRAFT"]


async def test_corrupt_trust_store_fails_closed(env):
    cfg, _, log, _ = env
    Path(cfg.trust_path).write_text("{bad")
    async with Client(build_proxy(cfg)) as c:
        with pytest.raises(ToolError):
            await c.call_tool("mail_send-email", {"to": ["a@b.c"], "subject": "s", "body": "b"})
    assert mail_calls(log) == []


async def test_approved_send_executes_exactly_once(env):
    arm(env)
    cfg, auth, log, _ = env
    r = req()
    a = auth.sign(challenge_for(r))
    async with Client(build_proxy(cfg)) as c:
        res = await c.call_tool("approved_send", {"request": r, "assertion": a})
        assert res.data["status"] == "sent"
        again = await c.call_tool("approved_send", {"request": r, "assertion": a})
        assert again.data == {"status": "rejected", "reason": "replayed"}
        with pytest.raises(ToolError):  # direct call still refused after an approval
            await c.call_tool("mail_send-email", {"to": ["a@b.c"], "subject": "s", "body": "b"})
    assert mail_calls(log) == ["SENT to ['x@example.com']"]


async def test_swapped_args_rejected_and_nothing_sent(env):
    arm(env)
    cfg, auth, log, _ = env
    r = req()
    a = auth.sign(challenge_for(r))
    r["args"]["to"] = ["evil@example.com"]
    async with Client(build_proxy(cfg)) as c:
        res = await c.call_tool("approved_send", {"request": r, "assertion": a})
    assert res.data == {"status": "rejected", "reason": "challenge_mismatch"}
    assert mail_calls(log) == []


async def test_approved_messages_send_and_non_sendable_tool(env):
    arm(env)
    cfg, auth, log, sent = env
    r = req(approval_id="B", nonce="NB", kind="messages", tool="messages_send_raw",
            args={"handle": "+15555550100", "text": "yo"})
    async with Client(build_proxy(cfg)) as c:
        res = await c.call_tool("approved_send", {"request": r, "assertion": auth.sign(challenge_for(r))})
        assert res.data["status"] == "sent"
        r2 = req(approval_id="C", nonce="NC", tool="mail_create-rule", args={"name": "r"})
        res2 = await c.call_tool("approved_send", {"request": r2, "assertion": auth.sign(challenge_for(r2))})
        assert res2.data == {"status": "rejected", "reason": "malformed"}
    assert sent == [("+15555550100", "yo")] and mail_calls(log) == []


async def test_audit_log_has_no_body(env):
    arm(env)
    cfg, auth, _, _ = env
    r = req()
    async with Client(build_proxy(cfg)) as c:
        await c.call_tool("approved_send", {"request": r, "assertion": auth.sign(challenge_for(r))})
    raw = Path(cfg.audit_path).read_text()
    assert "SECRET BODY" not in raw
    e = tail(cfg.audit_path, 1)[0]
    assert e["outcome"] == "sent" and e["label"] == "iphone" and e["recipient"] == "x@example.com"
    assert oct(Path(cfg.audit_path).stat().st_mode & 0o777) == "0o600"


async def test_unconfigured_origin_refuses(env):
    arm(env)
    cfg, auth, log, _ = env
    from dataclasses import replace
    r = req()
    async with Client(build_proxy(replace(cfg, origin=""))) as c:
        res = await c.call_tool("approved_send", {"request": r, "assertion": auth.sign(challenge_for(r))})
    assert res.data["status"] == "rejected" and mail_calls(log) == []


async def test_breakglass_requires_local_confirmation_and_is_single_use(env):
    from cider_bridge.gate import arm_breakglass
    arm(env)
    cfg, auth, log, _ = env
    r = req(approval_id="G1", nonce="NG1")
    async with Client(build_proxy(cfg)) as c:
        res = await c.call_tool("breakglass_send", {"request": r})  # the Pi could call this; nothing armed locally
        assert res.data["status"] == "rejected" and mail_calls(log) == []
        arm_breakglass(cfg, r)
        assert (await c.call_tool("breakglass_send", {"request": r})).data == {"status": "sent"}
        again = await c.call_tool("breakglass_send", {"request": r})
        assert again.data["status"] == "rejected"
        # arming one request does not release a different one
        other = req(approval_id="G2", nonce="NG2", args={"to": ["evil@example.com"], "subject": "s", "body": "b"})
        assert (await c.call_tool("breakglass_send", {"request": other})).data["status"] == "rejected"
    assert mail_calls(log) == ["SENT to ['x@example.com']"]
    assert tail(cfg.audit_path, 5)[-3]["label"] == "break-glass" or any(e.get("label") == "break-glass" for e in tail(cfg.audit_path, 9))
