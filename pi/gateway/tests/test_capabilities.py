import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import ToolError

from cider_gateway.app import build_app, make_approval_app, make_call_mac
from cider_gateway.approvals import Approvals
from cider_gateway.policy import decide
from cider_gateway.store import Store
from tests.conftest import serve
from tests.fixtures import fake_mac as fm


@pytest.fixture
def rig(fake_mac, make_cfg):
    fm.SENT.clear(); fm.APPROVED.clear(); fm.SHORTCUTS_RUN.clear()
    cfg = make_cfg(fake_mac)
    store = Store(":memory:")
    ap = Approvals(store, make_call_mac(cfg), lambda *a, **k: None)
    server, thread = serve(build_app(cfg, store=store, approvals=ap), cfg.port)
    yield f"http://127.0.0.1:{cfg.port}/mcp", ap, store, cfg
    server.should_exit = True
    thread.join(timeout=5)


def test_policy_allows_the_new_tools_and_hides_internal_ones():
    for ok in ("notes_append", "notes_update", "notes_delete", "files_search", "files_read", "files_write", "files_move",
               "files_delete", "focus_status", "shortcuts_list", "shortcuts_run", "hue_list", "hue_set", "hue_scene"):
        assert decide(ok, {}).allowed, ok
    for hidden in ("shortcuts_run_open", "shortcuts_run_gated", "approved_send", "breakglass_send", "enroll_begin", "remove_device"):
        assert not decide(hidden, {}).allowed, hidden


async def test_open_shortcut_runs_now_and_gated_is_held_for_passkey(rig):
    url, ap, store, cfg = rig
    async with Client(StreamableHttpTransport(url)) as c:
        out = (await c.call_tool("shortcuts_run", {"name": "Home Off"})).structured_content
        assert fm.SHORTCUTS_RUN == [("open", "Home Off", None)]
        held = (await c.call_tool("shortcuts_run", {"name": "Reset Weekly Sprint", "input": "week 50"})).structured_content
        assert held["status"] == "pending" and fm.SHORTCUTS_RUN == [("open", "Home Off", None)]
        for bad in ({"name": "Text Spammer Prank"}, {"name": "Home Off", "input": "x" * 4001}):
            with pytest.raises(ToolError):
                await c.call_tool("shortcuts_run", bad)
    card = ap.card(held["id"])
    assert card["kind"] == "shortcut" and card["request"]["tool"] == "shortcuts_run_gated"
    assert card["request"]["args"] == {"name": "Reset Weekly Sprint", "input": "week 50"}
    from cider_gateway.ui import templates
    html = templates.render_card({**card, "flags": []}, "n")
    assert "Reset Weekly Sprint" in html and "Removes reminders" in html and "week 50" in html and "action?" in html
    assert (await ap.decide_signed(held["id"], {}))["status"] == "sent"
    assert fm.SHORTCUTS_RUN[-1] == ("gated", "Reset Weekly Sprint", "week 50")


async def test_new_mac_tools_pass_through_the_gateway(rig):
    url, *_ = rig
    async with Client(StreamableHttpTransport(url)) as c:
        names = {t.name for t in await c.list_tools()}
        assert {"notes_append", "files_delete", "shortcuts_run"} <= names
        assert not names & {"shortcuts_run_open", "shortcuts_run_gated", "approved_send"}
        assert (await c.call_tool("files_delete", {"path": "/x"})).structured_content["trashed"] is True
