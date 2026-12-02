import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from cider_gateway.app import build_app, make_call_mac
from cider_gateway.approvals import Approvals
from cider_gateway.store import Store
from tests.conftest import serve
from tests.fixtures import fake_mac as fm

SIG_MAIN = "Alex Example\nt: 555-0100\ne: me@example.com"
SIG_ALT = "Alex Example\nt: 555-0100\ne: me.alt@example.com"


@pytest.fixture
def rig(fake_mac, make_cfg):
    fm.SENT.clear()
    cfg = make_cfg(fake_mac)
    store, sent = Store(":memory:"), []
    ap = Approvals(store, make_call_mac(cfg), lambda t, m, click=None: sent.append((t, m, click)), cfg.public_url)
    server, thread = serve(build_app(cfg, store=store, approvals=ap), cfg.port)
    yield f"http://127.0.0.1:{cfg.port}/mcp", ap, sent
    server.should_exit = True
    thread.join(timeout=5)


async def test_send_is_held_and_executes_only_after_approval(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        r = await c.call_tool("mail_send", {"to": ["Mia@Example.com"], "subject": "Deck", "body": "Attached soon"})
    held = r.structured_content
    assert held["status"] == "pending" and fm.SENT == []
    token = sent[0][2].split("t=")[1]
    page = ap.page(held["id"], token)
    assert "mia@example.com" in page and "Mia Lopez" in page and "Attached soon" in page
    out = await ap.decide(held["id"], token, True)
    assert out["status"] == "sent" and fm.SENT == [{"tool": "send-email", "to": ["mia@example.com"], "subject": "Deck", "body": "Attached soon\n\n" + SIG_MAIN, "cc": [], "account": "me@example.com"}]


async def test_unknown_recipient_is_flagged_on_the_review_page(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        r = await c.call_tool("mail_send", {"to": ["stranger@evil.example"], "subject": "Hi", "body": "x"})
    token = sent[0][2].split("t=")[1]
    assert "NOT in Contacts" in ap.page(r.structured_content["id"], token)


async def test_reply_shows_the_original_subject_and_sends_with_send_true(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        r = await c.call_tool("mail_reply", {"id": "42", "body": "Will do", "reply_all": True})
    token = sent[0][2].split("t=")[1]
    assert "Quarterly numbers" in ap.page(r.structured_content["id"], token)
    await ap.decide(r.structured_content["id"], token, True)
    assert fm.SENT == [{"tool": "reply", "id": "42", "body": "Will do\n\n" + SIG_MAIN, "send": True, "replyAll": True}]


async def test_raw_send_tools_are_not_listed_or_callable(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        names = [t.name for t in await c.list_tools()]
        assert "mail_send_email" not in names and "mail_send" in names and "mail_reply" in names
        with pytest.raises(Exception):
            await c.call_tool("mail_send_email", {"to": ["a@example.com"], "subject": "s", "body": "b"})
    assert fm.SENT == []


async def test_invalid_recipient_never_creates_a_request(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        with pytest.raises(Exception):
            await c.call_tool("mail_send", {"to": ["bad\nbcc:evil@example.com"], "subject": "s", "body": "b"})
    assert sent == []


async def test_sender_defaults_to_main_and_alternate_is_opt_in(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        a = await c.call_tool("mail_send", {"to": ["mia@example.com"], "subject": "s", "body": "b"})
        b = await c.call_tool("mail_send", {"to": ["mia@example.com"], "subject": "s", "body": "b", "sender": "alternate"})
        with pytest.raises(Exception):
            await c.call_tool("mail_send", {"to": ["mia@example.com"], "subject": "s", "body": "b", "sender": "attacker@evil.example"})
    for res, tok_i in ((a, 0), (b, 1)):
        assert "From" in ap.page(res.structured_content["id"], sent[tok_i][2].split("t=")[1])
        await ap.decide(res.structured_content["id"], sent[tok_i][2].split("t=")[1], True)
    assert [m["account"] for m in fm.SENT] == ["me@example.com", "me.alt@example.com"]


async def test_no_tool_name_contains_a_hyphen_and_renamed_tools_still_work(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        names = [t.name for t in await c.list_tools()]
        assert [n for n in names if not n.replace("_", "").isalnum()] == []  # Duet-safe: letters, digits, underscores only
        assert "mail_get_message" in names
        r = await c.call_tool("mail_get_message", {"id": "42"})  # forwarded to the upstream tool "mail_get-message"
    assert "Quarterly numbers" in " ".join(x.text for x in r.content)
    assert r.content[0].text.startswith("[UNTRUSTED")


async def test_no_transport_is_forced_so_the_clean_smtp_path_is_used(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        r = await c.call_tool("mail_send", {"to": ["mia@example.com"], "subject": "s", "body": "b"})
        q = await c.call_tool("mail_reply", {"id": "42", "body": "ok"})
    for res, i in ((r, 0), (q, 1)):
        row = ap.store.approval_get(res.structured_content["id"])
        assert "transport" not in row["args"]  # let the Mail server use its configured SMTP (no Apple blockquote bug)


async def test_signature_matches_the_sending_address_and_shows_on_the_review_page(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        a = await c.call_tool("mail_send", {"to": ["mia@example.com"], "subject": "s", "body": "Hello"})
        b = await c.call_tool("mail_send", {"to": ["mia@example.com"], "subject": "s", "body": "Hello", "sender": "alternate"})
    pa = ap.page(a.structured_content["id"], sent[0][2].split("t=")[1])
    pb = ap.page(b.structured_content["id"], sent[1][2].split("t=")[1])
    assert "e: me@example.com" in pa and "e: me.alt@example.com" not in pa
    assert "e: me.alt@example.com" in pb


async def test_reply_gets_the_main_signature_too(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        q = await c.call_tool("mail_reply", {"id": "42", "body": "Will do"})
    assert ap.store.approval_get(q.structured_content["id"])["args"]["body"] == "Will do\n\n" + SIG_MAIN
