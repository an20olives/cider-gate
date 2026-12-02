import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from cider_gateway.app import build_app, make_call_mac
from cider_gateway.approvals import Approvals
from cider_gateway.store import Store
from tests.conftest import serve
from tests.fixtures import fake_mac as fm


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


async def test_send_to_a_contact_is_held_then_sent_after_approval(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        r = await c.call_tool("messages_send", {"to": "Mia", "text": "Running 10 min late"})
    assert r.structured_content["status"] == "pending" and fm.SENT == []
    tok = sent[0][2].split("t=")[1]
    page = ap.page(r.structured_content["id"], tok)
    assert "Mia Lopez" in page and "+1 555 010 0000" in page and "Running 10 min late" in page
    assert "Running 10 min late" not in sent[0][1]  # not in the push notification
    await ap.decide(r.structured_content["id"], tok, True)
    assert fm.SENT == [{"tool": "imessage", "handle": "+1 555 010 0000", "text": "Running 10 min late"}]


async def test_unknown_or_ambiguous_recipient_is_refused_without_a_request(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        for who in ("Nobody Atall", "Dana", "+15559998888"):
            with pytest.raises(Exception):
                await c.call_tool("messages_send", {"to": who, "text": "hi"})
    assert sent == [] and fm.SENT == []


async def test_raw_send_tool_hidden_and_reads_listed(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        names = [t.name for t in await c.list_tools()]
        assert "messages_send_raw" not in names and "messages_send" in names
        with pytest.raises(Exception):
            await c.call_tool("messages_send_raw", {"handle": "+15550100000", "text": "x"})
    assert fm.SENT == []


async def test_exact_full_name_resolves_when_a_substring_would_be_ambiguous(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        r = await c.call_tool("messages_send", {"to": "dana a", "text": "hi"})  # matches Dana A and Dana B by substring; exact name is unique
    assert r.structured_content["status"] == "pending"
    assert "Dana A" in ap.page(r.structured_content["id"], sent[0][2].split("t=")[1])


async def test_label_picks_the_business_number_and_default_stays_first(rig):
    url, ap, sent = rig
    async with Client(StreamableHttpTransport(url)) as c:
        biz = await c.call_tool("messages_send", {"to": "Mia", "text": "hi", "label": "business"})
        dflt = await c.call_tool("messages_send", {"to": "Mia", "text": "hi"})
        with pytest.raises(Exception):
            await c.call_tool("messages_send", {"to": "Mia", "text": "hi", "label": "fax"})
    assert "+1 555 010 9999" in ap.page(biz.structured_content["id"], sent[0][2].split("t=")[1])
    assert "+1 555 010 0000" in ap.page(dflt.structured_content["id"], sent[1][2].split("t=")[1])
