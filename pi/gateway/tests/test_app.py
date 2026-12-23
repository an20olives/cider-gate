import time

import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from cider_gateway.app import build_app
from tests.conftest import free_port, serve


@pytest.fixture
def gateway(fake_mac, make_cfg):
    cfg = make_cfg(fake_mac)
    server, t = serve(build_app(cfg), cfg.port)
    yield f"http://127.0.0.1:{cfg.port}/mcp"
    server.should_exit = True
    t.join(timeout=5)


async def test_tools_list_matches_mac(gateway):
    async with Client(StreamableHttpTransport(gateway)) as c:
        names = sorted(t.name for t in await c.list_tools())
    assert names == ["cider_approval_status", "cider_queue_status", "contacts_search", "files_delete", "hue_list", "hue_set", "mail_get_message", "mail_reply",
                     "mail_reply_to_message", "mail_send", "messages_send", "notes_append", "reminders_lists", "reminders_system_guide",
                     "reminders_tasks", "shortcuts_list", "shortcuts_run"]
    assert "mail_send_email" not in names  # raw send tool is never exposed


async def test_call_passes_through(gateway):
    async with Client(StreamableHttpTransport(gateway)) as c:
        r = await c.call_tool("reminders_lists", {"action": "read"})
    assert r.content[0].text == "lists:read:None"


async def test_mac_down_gives_unreachable_error_within_15s(make_cfg):
    cfg = make_cfg(f"http://127.0.0.1:{free_port()}/mcp")
    server, t = serve(build_app(cfg), cfg.port)
    try:
        start = time.monotonic()
        async with Client(StreamableHttpTransport(f"http://127.0.0.1:{cfg.port}/mcp")) as c:
            with pytest.raises(Exception) as e:
                await c.call_tool("reminders_lists", {"action": "read"})
        assert "Mac unreachable" in str(e.value)
        assert time.monotonic() - start < 15
    finally:
        server.should_exit = True
        t.join(timeout=5)


async def test_denied_call_never_reaches_mac_and_is_audited(fake_mac, make_cfg, tmp_path):
    import json

    cfg = make_cfg(fake_mac)
    audit = tmp_path / "audit.jsonl"
    server, t = serve(build_app(cfg, audit_path=audit), cfg.port)
    try:
        async with Client(StreamableHttpTransport(f"http://127.0.0.1:{cfg.port}/mcp")) as c:
            with pytest.raises(Exception) as e:
                await c.call_tool("reminders_lists", {"action": "delete", "name": "Inbox"})
            ok = await c.call_tool("reminders_lists", {"action": "read"})
        assert "not allowed" in str(e.value).lower()
        assert ok.content[0].text == "lists:read:None"
        rows = [json.loads(x) for x in audit.read_text().splitlines()]
        assert [r["outcome"] for r in rows] == ["denied", "ok"]
        assert "Inbox" not in audit.read_text()
    finally:
        server.should_exit = True
        t.join(timeout=5)


async def test_offline_cycle_cache_queue_and_replay(make_cfg, tmp_path):
    from cider_gateway.app import build_app, make_call_mac
    from cider_gateway.replay import Replayer
    from cider_gateway.store import Store
    from tests.conftest import MAC_TOKEN
    from tests.fixtures.fake_mac import app as fake_mac_app

    port = free_port()
    mac_srv, mac_t = serve(fake_mac_app(MAC_TOKEN), port)
    cfg = make_cfg(f"http://127.0.0.1:{port}/mcp")
    store = Store(":memory:")
    audit_file = tmp_path / 'audit.jsonl'
    gw, gw_t = serve(build_app(cfg, store=store, audit_path=audit_file), cfg.port)
    url = f"http://127.0.0.1:{cfg.port}/mcp"
    try:
        async with Client(StreamableHttpTransport(url)) as c:
            assert (await c.call_tool("reminders_lists", {"action": "read"})).content[0].text == "lists:read:None"
            mac_srv.should_exit = True
            mac_t.join(timeout=5)
            cached = await c.call_tool("reminders_lists", {"action": "read"})
            assert "offline" in cached.content[0].text.lower()
            queued = await c.call_tool("reminders_tasks", {"action": "create", "id": "x"})
            assert queued.structured_content["queued"] is True
            status = await c.call_tool("cider_queue_status", {})
            assert status.structured_content["pending"] == 1
        assert store.stats()["pending"] == 1
        assert '"outcome": "queued"' in audit_file.read_text()
        mac_srv, mac_t = serve(fake_mac_app(MAC_TOKEN), port)
        await Replayer(store, make_call_mac(cfg)).step()
        assert store.stats() == {"pending": 0, "done": 1, "failed": 0}
    finally:
        for s, t in ((gw, gw_t), (mac_srv, mac_t)):
            s.should_exit = True
            t.join(timeout=5)
