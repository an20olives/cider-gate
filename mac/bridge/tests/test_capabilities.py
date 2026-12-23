import json
import sys
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from cider_bridge import files, notes, shortcuts
from cider_bridge.approval_request import challenge_for
from cider_bridge.config import Config
from cider_bridge.server import build_proxy
from cider_bridge.trust import TrustStore
from tests.fixtures.authenticator import TestAuthenticator

FX = Path(__file__).parent / "fixtures"
ORIGIN, RP = "https://pi.example.ts.net:10003", "pi.example.ts.net"


@pytest.fixture
def env(tmp_path, monkeypatch):
    root = tmp_path / "docs"; root.mkdir()
    (root / "a.md").write_text("hello oat milk")
    monkeypatch.setattr(files, "load_config", lambda *a, **k: files.FilesConfig([root]))
    monkeypatch.setattr(files, "_default_trasher", lambda p: p.unlink())
    ran = []

    def fake_cli(name, inp, out):
        ran.append(name)
        Path(out).write_text("ok:" + name)
        return 0, ""
    monkeypatch.setattr(shortcuts, "_run_cli", fake_cli)
    cfg = Config(host="", port=0, token="x" * 40, upstream=[sys.executable, str(FX / "echo_server.py")], origin=ORIGIN,
                 trust_path=str(tmp_path / "p.json"), spent_path=str(tmp_path / "s.json"), audit_path=str(tmp_path / "a.jsonl"))
    return cfg, root, ran


async def test_tools_exist_with_tiered_annotations(env):
    cfg, *_ = env
    async with Client(build_proxy(cfg)) as c:
        tools = {t.name: t.annotations for t in await c.list_tools()}
    for ro in ("focus_status", "files_search", "files_read", "shortcuts_list"):
        assert tools[ro].readOnlyHint is True, ro
    for ask in ("notes_update", "notes_delete", "files_write", "files_move", "files_delete"):
        assert tools[ask].readOnlyHint is False and tools[ask].destructiveHint is True, ask
    assert tools["notes_append"].destructiveHint is False and tools["shortcuts_run_open"].destructiveHint is False


async def test_files_flow_and_escape_refused(env):
    cfg, root, _ = env
    async with Client(build_proxy(cfg)) as c:
        hit = (await c.call_tool("files_search", {"query": "oat"})).structured_content["result"][0]
        assert hit["name"] == "a.md"
        assert "oat milk" in (await c.call_tool("files_read", {"path": hit["path"]})).structured_content["text"]
        await c.call_tool("files_write", {"path": str(root / "b.txt"), "text": "new"})
        await c.call_tool("files_move", {"src": str(root / "b.txt"), "dst": str(root / "c.txt")})
        await c.call_tool("files_delete", {"path": str(root / "c.txt")})
        assert not (root / "c.txt").exists()
        with pytest.raises(ToolError, match="outside"):
            await c.call_tool("files_read", {"path": "/etc/hosts"})


async def test_open_shortcut_runs_gated_and_unknown_refused(env):
    cfg, _, ran = env
    async with Client(build_proxy(cfg)) as c:
        out = (await c.call_tool("shortcuts_run_open", {"name": "Home Off"})).structured_content
        assert out["output"] == "ok:Home Off"
        for name in ("Reset Weekly Sprint", "Text Spammer Prank"):
            with pytest.raises(ToolError):
                await c.call_tool("shortcuts_run_open", {"name": name})
        names = {s["name"]: s["class"] for s in (await c.call_tool("shortcuts_list")).structured_content["result"]}
        assert names["Reset Weekly Sprint"] == "gated"
    assert ran == ["Home Off"]


async def test_gated_shortcut_only_runs_through_approved_send_once_armed(env):
    cfg, _, ran = env
    auth = TestAuthenticator(ORIGIN, RP)
    TrustStore(cfg.trust_path).add(auth.credential_id, auth.public_key_b64, "iphone", 1.0)
    req = {"approval_id": "S1", "kind": "shortcut", "tool": "shortcuts_run_gated", "args": {"name": "Reset Weekly Sprint"},
           "expires_at": 9_999_999_999, "nonce": "NS1"}
    async with Client(build_proxy(cfg)) as c:
        with pytest.raises(ToolError, match="approved send"):
            await c.call_tool("shortcuts_run_gated", {"name": "Reset Weekly Sprint"})
        res = await c.call_tool("approved_send", {"request": req, "assertion": auth.sign(challenge_for(req))})
        assert res.data["status"] == "sent"
    assert ran == ["Reset Weekly Sprint"]


async def test_notes_tools_pass_text_as_data(env, monkeypatch):
    cfg, *_ = env
    seen = []
    monkeypatch.setattr(notes, "_call", lambda action, args, runner: seen.append((action, args)) or {"id": "1", "name": "n"})
    async with Client(build_proxy(cfg)) as c:
        await c.call_tool("notes_append", {"id": "x", "text": 'a"; do shell script "x'})
        await c.call_tool("notes_delete", {"id": "x"})
    assert [a for a, _ in seen] == ["append", "delete"] and 'do shell script' in seen[0][1]["html"]
