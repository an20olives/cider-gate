"""Tool list survives a Mac that is "half offline": its Tailscale route exists but nothing answers.

Seen live 2026-12-09: Tailscale stopped on the Mac, the Pi still had a route, so requests hung until the
12 s MCP timeout (an McpError, not a connect error). The gateway then returned no tools at all.
"""
import socket
import time

import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from cider_gateway import app as gateway_app
from cider_gateway import resilient
from cider_gateway.app import build_app
from cider_gateway.store import Store
from tests.conftest import serve


@pytest.fixture
def silent_mac():
    """Accepts TCP connections (kernel backlog) but never reads or replies."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(64)
    yield f"http://127.0.0.1:{s.getsockname()[1]}/mcp"
    s.close()


async def _tool_names(cfg, store):
    server, t = serve(build_app(cfg, store=store), cfg.port)
    try:
        async with Client(StreamableHttpTransport(f"http://127.0.0.1:{cfg.port}/mcp")) as c:
            return sorted(x.name for x in await c.list_tools())
    finally:
        server.should_exit = True
        t.join(timeout=5)


async def test_silent_mac_serves_saved_tool_list_quickly(fake_mac, silent_mac, make_cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(gateway_app, "MAC_TIMEOUT_S", 3)
    monkeypatch.setattr(resilient, "LIST_TIMEOUT_S", 0.5, raising=False)
    store = Store(tmp_path / "q.db")
    online = await _tool_names(make_cfg(fake_mac), store)  # saves the snapshot
    assert "reminders_tasks" in online

    start = time.monotonic()
    offline = await _tool_names(make_cfg(silent_mac), store)
    assert offline == online
    assert time.monotonic() - start < 2.5  # capped by LIST_TIMEOUT_S, not the 3 s MCP timeout


async def test_silent_mac_without_snapshot_still_errors(silent_mac, make_cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(gateway_app, "MAC_TIMEOUT_S", 3)
    monkeypatch.setattr(resilient, "LIST_TIMEOUT_S", 0.5, raising=False)
    with pytest.raises(Exception):
        await _tool_names(make_cfg(silent_mac), Store(tmp_path / "q.db"))
