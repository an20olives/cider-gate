from types import SimpleNamespace

import httpx
import pytest
from fastmcp.exceptions import ToolError
from fastmcp.tools.tool import ToolResult

from cider_gateway.offline import Offline, cache_key, classify, is_connect_failure
from cider_gateway.store import Store


def ctx(tool, args):
    return SimpleNamespace(message=SimpleNamespace(name=tool, arguments=args))


@pytest.mark.parametrize("tool,args,kind", [
    ("reminders_tasks", {"action": "read"}, "read"),
    ("calendar_events", {"action": "read"}, "read"),
    ("reminders_tasks", {"action": "create", "title": "x"}, "write"),
    ("reminders_tasks", {"action": "update", "id": "A"}, "write"),
    ("reminders_tasks", {"action": "delete", "id": "A"}, "write"),
    ("reminders_subtasks", {"action": "toggle", "reminderId": "A"}, "write"),
    ("reminders_native_tags", {"id": "A", "tags": ["a"]}, "write"),
    ("cider_queue_status", {}, "other"),
    ("contacts_search", {"query": "x"}, "read"),
    ("notes_search", {"query": "x"}, "read"),
    ("notes_read", {"id": "x"}, "read"),
    ("notes_create", {"title": "x"}, "write"),
])
def test_classify(tool, args, kind):
    assert classify(tool, args) == kind


def test_cache_key_is_order_independent():
    assert cache_key("t", {"a": 1, "b": 2}) == cache_key("t", {"b": 2, "a": 1})
    assert cache_key("t", {"a": 1}) != cache_key("t", {"a": 2})


def test_connect_failure_detection_walks_cause_chain():
    inner = httpx.ConnectError("refused")
    try:
        try:
            raise inner
        except Exception as e:
            raise RuntimeError("wrapped") from e
    except RuntimeError as outer:
        assert is_connect_failure(outer)
    assert not is_connect_failure(ValueError("nope"))
    assert not is_connect_failure(httpx.ReadTimeout("slow"))  # ambiguous: request may have been sent


def down(_ctx):
    async def call_next(c):
        raise httpx.ConnectError("Mac asleep")
    return call_next


def up(result):
    async def call_next(c):
        return result
    return call_next


def tr(structured):
    return ToolResult(content="ok", structured_content=structured)


@pytest.fixture
def mw(tmp_path):
    return Offline(Store(tmp_path / "q.db"), clock=lambda: 1000.0)


async def test_read_when_up_is_cached_then_served_when_down(mw):
    c = ctx("reminders_tasks", {"action": "read"})
    first = await mw.on_call_tool(c, up(tr({"records": [{"title": "A"}]})))
    assert first.structured_content == {"records": [{"title": "A"}]}
    served = await mw.on_call_tool(c, down(c))
    assert served.structured_content["records"] == [{"title": "A"}]
    assert "offline" in served.content[0].text.lower()
    assert [c.text for c in served.content[1:]] == ["ok"]  # original text kept as its own block, not JSON-wrapped


async def test_read_when_down_and_never_cached_errors(mw):
    with pytest.raises(ToolError) as e:
        await mw.on_call_tool(ctx("reminders_tasks", {"action": "read"}), down(None))
    assert "Mac unreachable" in str(e.value)


async def test_write_when_down_is_queued(mw):
    r = await mw.on_call_tool(ctx("reminders_tasks", {"action": "create", "title": "Buy milk"}), down(None))
    q = mw.store.queue_pending()
    assert len(q) == 1 and q[0]["args"]["title"] == "Buy milk"
    assert r.structured_content["queued"] is True
    assert r.structured_content["id"] == f"queued-{q[0]['id']}"


async def test_write_when_up_passes_through_untouched(mw):
    r = await mw.on_call_tool(ctx("reminders_tasks", {"action": "create", "title": "x"}), up(tr({"records": [1]})))
    assert r.structured_content == {"records": [1]} and mw.store.queue_pending() == []


async def test_ambiguous_failure_is_not_queued(mw):
    async def slow(c):
        raise httpx.ReadTimeout("no response")
    with pytest.raises(ToolError):
        await mw.on_call_tool(ctx("reminders_tasks", {"action": "create", "title": "x"}), slow)
    assert mw.store.queue_pending() == []


async def test_other_tools_untouched(mw):
    r = await mw.on_call_tool(ctx("cider_queue_status", {}), up(tr({"pending": 0})))
    assert r.structured_content == {"pending": 0}


async def test_proxy_style_connect_toolerror_counts_as_offline(mw):
    async def proxy_down(c):
        raise ToolError("Client failed to connect: All connection attempts failed")

    r = await mw.on_call_tool(ctx("reminders_tasks", {"action": "create", "title": "x"}), proxy_down)
    assert r.structured_content["queued"] is True
    with pytest.raises(ToolError):  # a real tool error from the Mac is passed through, not queued
        async def rejected(c):
            raise ToolError("Invalid date: nope")
        await mw.on_call_tool(ctx("reminders_tasks", {"action": "create", "title": "y"}), rejected)
    assert len(mw.store.queue_pending()) == 1
