import json

import pytest

from cider_bridge import notes


def test_scripts_pass_arguments_as_json_not_string_concatenation():
    nasty = 'a"; do shell script "rm -rf /'
    src = notes.build_script("search", {"query": nasty, "limit": 5})
    assert nasty not in src  # arguments never interpolated into the script text
    assert json.loads(notes.encode_args({"query": nasty, "limit": 5}))["query"] == nasty


def test_only_known_actions_exist():
    for ok in ("folders", "search", "read", "create"):
        notes.build_script(ok, {})
    for bad in ("delete", "move", "update", "empty_trash"):
        with pytest.raises(ValueError):
            notes.build_script(bad, {})


def test_search_validation():
    for bad in ("", " ", "x" * 200):
        with pytest.raises(ValueError):
            notes.search_notes(bad, runner=lambda *a, **k: "[]")


def test_create_validation_and_size_cap():
    with pytest.raises(ValueError):
        notes.create_note("", "body", runner=lambda *a, **k: "{}")
    with pytest.raises(ValueError):
        notes.create_note("t", "x" * 60_000, runner=lambda *a, **k: "{}")


def test_parse_runner_output():
    out = notes.search_notes("acme", runner=lambda action, args: json.dumps([{"id": "x-coredata://1", "name": "Acme call", "folder": "Work", "snippet": "hi"}]))
    assert out[0]["name"] == "Acme call"


def test_runner_error_is_readable():
    def boom(action, args):
        raise RuntimeError("Not authorized to send Apple events to Notes")
    with pytest.raises(RuntimeError) as e:
        notes.search_notes("x", runner=boom)
    assert "Notes" in str(e.value)


def test_create_script_lets_notes_derive_the_title_from_the_body():
    src = notes.build_script("create", {})
    assert "name: a.title" not in src and "body: a.html" in src
