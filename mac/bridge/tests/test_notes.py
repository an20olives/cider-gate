import json

import pytest

from cider_bridge import notes


def test_scripts_pass_arguments_as_json_not_string_concatenation():
    nasty = 'a"; do shell script "rm -rf /'
    src = notes.build_script("search", {"query": nasty, "limit": 5})
    assert nasty not in src  # arguments never interpolated into the script text
    assert json.loads(notes.encode_args({"query": nasty, "limit": 5}))["query"] == nasty


def test_only_known_actions_exist():
    for ok in ("folders", "search", "read", "create", "append", "update", "delete"):
        notes.build_script(ok, {})
    for bad in ("move", "empty_trash", "purge"):  # delete only ever goes to Recently Deleted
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


def _capture():
    calls = []

    def runner(action, args):
        calls.append((action, args))
        return json.dumps({"id": "x", "name": "n", "text": "Old title\nold body"})
    return calls, runner


def test_append_update_delete_pass_text_as_json_data():
    import json as _j  # noqa: F401
    calls, r = _capture()
    notes.append_note("id1", 'a "quote" <b>\nline2', r)
    notes.update_note("id1", title="T", body="B", runner=r)
    notes.delete_note("id1", r)
    assert [c[0] for c in calls] == ["append", "update", "delete"]
    assert "&lt;b&gt;" in calls[0][1]["html"] and calls[1][1]["html"].startswith("<h1>T</h1>")
    assert calls[2][1] == {"id": "id1"}
    for action in ("append", "update", "delete"):
        assert "quote" not in notes.build_script(action, {})  # user text is never in the script


def test_update_keeps_the_part_not_given_and_validates():
    calls, r = _capture()
    notes.update_note("id1", title="New", runner=r)
    assert calls[-1][1]["html"] == "<h1>New</h1><div>old body</div>"
    notes.update_note("id1", body="fresh", runner=r)
    assert calls[-1][1]["html"] == "<h1>Old title</h1><div>fresh</div>"
    for bad in (dict(), dict(title="  "), dict(title="x" * 201)):
        with pytest.raises(ValueError):
            notes.update_note("id1", runner=r, **bad)
    with pytest.raises(ValueError):
        notes.append_note("id1", "  ", r)
    with pytest.raises(ValueError):
        notes.delete_note("", r)
