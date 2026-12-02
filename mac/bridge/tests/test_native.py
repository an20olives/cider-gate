import pytest

from cider_bridge.native import build_update_args, find_event_binary


def test_build_args_enables_shortcuts_and_joins_tags():
    args = build_update_args("9A61E631-67AA-4B70-BBCC-F93E29A9A426", ["work", "acme"])
    assert args == ["reminders", "update", "--id", "9A61E631-67AA-4B70-BBCC-F93E29A9A426",
                    "--tags", "work,acme", "--json"]
    assert "--no-shortcuts" not in args


@pytest.mark.parametrize("tags", [[""], ["a,b"], ["-x"], ["a\nb"], ["x" * 60]])
def test_rejects_bad_tags(tags):
    with pytest.raises(ValueError):
        build_update_args("9A61E631-67AA-4B70-BBCC-F93E29A9A426", tags)


@pytest.mark.parametrize("rid", ["", "abc; rm -rf /", "--id", "../x"])
def test_rejects_bad_id(rid):
    with pytest.raises(ValueError):
        build_update_args(rid, ["a"])


def test_find_event_binary_prefers_env_then_cache(tmp_path):
    b = tmp_path / "x" / "node_modules" / "mcp-server-apple-events" / "bin" / "event"
    b.parent.mkdir(parents=True)
    b.write_text("#!/bin/sh\n")
    b.chmod(0o755)
    assert find_event_binary(env={}, cache_root=tmp_path) == str(b)
    other = tmp_path / "custom-event"
    other.write_text("#!/bin/sh\n")
    other.chmod(0o755)
    assert find_event_binary(env={"CIDER_EVENT_BIN": str(other)}, cache_root=tmp_path) == str(other)


def test_find_event_binary_missing(tmp_path):
    with pytest.raises(FileNotFoundError):
        find_event_binary(env={}, cache_root=tmp_path)


def test_parse_output_always_returns_dict():
    from cider_bridge.native import parse_output

    assert parse_output('{"id": "A", "list": "Inbox"}') == {"id": "A", "list": "Inbox"}
    assert parse_output('"Friday"') == {"ok": True, "output": '"Friday"'}
    assert parse_output("-1") == {"ok": True, "output": "-1"}
    assert parse_output('Note: shortcut ran\n{"id": "A"}') == {"id": "A"}
    assert parse_output("") == {"ok": True, "output": ""}


def test_empty_list_clears_native_tags():
    args = build_update_args("9A61E631-67AA-4B70-BBCC-F93E29A9A426", [])
    assert args[-3:] == ["--tags", "", "--json"]
