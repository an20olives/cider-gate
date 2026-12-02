import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from cider_bridge import server
from cider_bridge.autotag import needs_native_sync, tags_from_notes
from cider_bridge.config import Config
from tests.test_server import free_port

FIXTURE = str(Path(__file__).parent / "fixtures" / "fake_apple.py")
TOKEN = "t" * 32


def test_tags_from_notes():
    assert tags_from_notes("[#work] [#acme]\nbody [#notatag") == ["work", "acme"]
    assert tags_from_notes("no tags here") == []
    assert tags_from_notes(None) == []


@pytest.mark.parametrize("tool,args,expected", [
    ("reminders_tasks", {"action": "create", "tags": ["a"]}, True),
    ("reminders_tasks", {"action": "update", "addTags": ["a"]}, True),
    ("reminders_tasks", {"action": "update", "removeTags": ["a"]}, True),
    ("reminders_tasks", {"action": "read", "filterTags": ["a"]}, False),
    ("reminders_tasks", {"action": "create", "title": "x"}, False),
    ("reminders_tasks", {"action": "delete", "id": "x"}, False),
    ("calendar_events", {"action": "create", "tags": ["a"]}, False),
])
def test_needs_native_sync(tool, args, expected):
    assert needs_native_sync(tool, args) is expected


@pytest.fixture
def served(monkeypatch):
    calls = []
    monkeypatch.setattr(server.native, "set_native_tags", lambda rid, tags: calls.append((rid, tags)) or {"ok": True})
    cfg = Config(host="127.0.0.1", port=free_port(), token=TOKEN, upstream=[sys.executable, FIXTURE])
    srv = uvicorn.Server(uvicorn.Config(server.build_app(cfg), host=cfg.host, port=cfg.port, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield cfg, calls
    srv.should_exit = True
    t.join(timeout=5)


def client(cfg):
    return Client(StreamableHttpTransport(f"http://127.0.0.1:{cfg.port}/mcp", headers={"Authorization": f"Bearer {TOKEN}"}))


async def test_create_with_tags_syncs_native(served):
    cfg, calls = served
    async with client(cfg) as c:
        r = await c.call_tool("reminders_tasks", {"action": "create", "title": "x", "tags": ["a", "b"]})
    assert calls == [("AAAAAAAA-1111-2222-3333-444444444444", ["a", "b"])]
    assert r.structured_content["records"][0]["title"] == "x"


async def test_read_does_not_sync(served):
    cfg, calls = served
    async with client(cfg) as c:
        await c.call_tool("reminders_tasks", {"action": "read"})
    assert calls == []


async def test_native_failure_does_not_fail_the_call(served, monkeypatch):
    cfg, calls = served

    def boom(rid, tags):
        raise RuntimeError("shortcut denied")

    monkeypatch.setattr(server.native, "set_native_tags", boom)
    async with client(cfg) as c:
        r = await c.call_tool("reminders_tasks", {"action": "create", "title": "x", "tags": ["a"]})
    assert r.structured_content["records"][0]["id"]


async def test_removing_last_tag_clears_native_tags(served):
    cfg, calls = served
    async with client(cfg) as c:
        await c.call_tool("reminders_tasks", {"action": "update", "id": "AAAAAAAA-1111-2222-3333-444444444444", "removeTags": ["a"]})
    assert calls == [("AAAAAAAA-1111-2222-3333-444444444444", [])]
