import json

from cider_bridge import focus


def write(tmp_path, records, modes=None):
    (tmp_path / "Assertions.json").write_text(json.dumps({"data": [{"storeAssertionRecords": records}] if records is not None else [{}]}))
    (tmp_path / "ModeConfigurations.json").write_text(json.dumps({"data": [{"modeConfigurations": modes or {
        "com.apple.focus.work": {"mode": {"name": "Work"}}}}]}))


def test_active_mode_name(tmp_path):
    write(tmp_path, [{"assertionDetails": {"assertionDetailsModeIdentifier": "com.apple.focus.work"}}])
    assert focus.status(tmp_path) == {"active": True, "mode": "Work"}


def test_unknown_identifier_falls_back_to_it(tmp_path):
    write(tmp_path, [{"assertionDetails": {"assertionDetailsModeIdentifier": "com.example.custom"}}])
    assert focus.status(tmp_path) == {"active": True, "mode": "com.example.custom"}


def test_none_active(tmp_path):
    write(tmp_path, None)
    r = focus.status(tmp_path)
    assert r["active"] is False and r["mode"] is None and "elsewhere" in r["note"]


def test_unreadable_is_unknown_not_an_error(tmp_path):
    r = focus.status(tmp_path / "missing")
    assert r["active"] is None and "Full Disk Access" in r["note"]
