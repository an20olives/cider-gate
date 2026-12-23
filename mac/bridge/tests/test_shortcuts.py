import subprocess
from pathlib import Path

import pytest

from cider_bridge import shortcuts
from cider_bridge.shortcuts import ShortcutError


def cfg():
    return shortcuts.load_config(Path("/nonexistent/shortcuts.toml"))


def fake(output="done", code=0, err="", seen=None):
    def runner(name, inp, out):
        if seen is not None:
            seen.append((name, Path(inp).read_text() if inp else None))
        Path(out).write_text(output)
        return code, err
    return runner


def test_defaults_classify_home_open_and_destructive_gated():
    c = cfg()
    assert c.entries["Home Off"]["class"] == "open" and c.entries["Reset Weekly Sprint"]["class"] == "gated"
    for banned in ("Text Spammer Prank", "ChatGPT Reply", "ChatGPT", "Gemini", "Summarize", "View Assist", "Screenshot Utility"):
        assert banned not in c.entries


def test_unknown_and_class_mismatch_refused():
    with pytest.raises(ShortcutError, match="allow-list"):
        shortcuts.run(cfg(), "Text Spammer Prank", runner=fake())
    with pytest.raises(ShortcutError, match="passkey"):
        shortcuts.run(cfg(), "Reset Weekly Sprint", runner=fake())
    with pytest.raises(ShortcutError, match="not a gated"):
        shortcuts.run(cfg(), "Home Off", want="gated", runner=fake())


def test_input_goes_through_a_file_and_output_is_capped():
    seen = []
    nasty = 'x"; do shell script "rm -rf /'
    r = shortcuts.run(cfg(), "Home Off", text=nasty, runner=fake("y" * 5000, seen=seen))
    assert seen == [("Home Off", nasty)] and len(r["output"]) == 4000 and r["truncated"]
    with pytest.raises(ShortcutError, match="too long"):
        shortcuts.run(cfg(), "Home Off", text="a" * 4001, runner=fake())


def test_failure_and_timeout_are_reported():
    with pytest.raises(ShortcutError, match="boom"):
        shortcuts.run(cfg(), "Home Off", runner=fake(code=1, err="boom"))

    def slow(name, inp, out):
        raise subprocess.TimeoutExpired("shortcuts", 30)
    with pytest.raises(ShortcutError, match="did not finish"):
        shortcuts.run(cfg(), "Home Off", runner=slow)


def test_toml_override_and_validation(tmp_path):
    p = tmp_path / "s.toml"
    p.write_text('[shortcuts."Only One"]\nclass = "gated"\nnote = "n"\n')
    assert list(shortcuts.load_config(p).entries) == ["Only One"]
    p.write_text('[shortcuts."Bad"]\nclass = "yolo"\n')
    with pytest.raises(ShortcutError):
        shortcuts.load_config(p)
    assert shortcuts.list_allowed(shortcuts.load_config(tmp_path / "none"))[0]["name"] == "10 Min Timer"
