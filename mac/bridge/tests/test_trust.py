import json
import os
import stat

import pytest

from cider_bridge.trust import SpentStore, TrustError, TrustStore


def test_round_trip_and_mode(tmp_path):
    t = TrustStore(tmp_path / "d" / "passkeys.json")
    assert not t.armed()
    t.add("cid1", "pk1", "iphone", 1.0)
    t.add("cid2", "pk2", "mac", 2.0)
    assert t.armed()
    assert t.get("cid1")["label"] == "iphone"
    assert t.get("nope") is None
    assert [d["label"] for d in t.list()] == ["iphone", "mac"]
    assert stat.S_IMODE(os.stat(tmp_path / "d" / "passkeys.json").st_mode) == 0o600
    assert t.remove("iphone") is True
    assert t.remove("iphone") is False
    assert t.remove("mac") and not t.armed()


def test_duplicates_rejected(tmp_path):
    t = TrustStore(tmp_path / "p.json")
    t.add("c", "k", "iphone", 1.0)
    with pytest.raises(ValueError):
        t.add("c", "k2", "other", 1.0)
    with pytest.raises(ValueError):
        t.add("c2", "k2", "iphone", 1.0)


def test_corrupt_file_never_resets(tmp_path):
    p = tmp_path / "p.json"
    p.write_text("{not json")
    t = TrustStore(p)
    with pytest.raises(TrustError):
        t.armed()
    with pytest.raises(TrustError):
        t.add("c", "k", "l", 1.0)
    assert p.read_text() == "{not json"


def test_spent_store(tmp_path):
    now = [100.0]
    s = SpentStore(tmp_path / "s.json", clock=lambda: now[0])
    assert s.spend("k", 200.0) is True
    assert s.spend("k", 200.0) is False
    assert stat.S_IMODE(os.stat(tmp_path / "s.json").st_mode) == 0o600
    now[0] = 300.0
    assert s.spend("k", 400.0) is True  # pruned after expiry
    assert "k" in json.loads((tmp_path / "s.json").read_text())
