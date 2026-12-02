from cider_gateway.store import Store


def test_cache_roundtrip_and_overwrite(tmp_path):
    s = Store(tmp_path / "q.db")
    assert s.cache_get("k") is None
    s.cache_put("k", {"a": 1}, 100.0)
    s.cache_put("k", {"a": 2}, 200.0)
    assert s.cache_get("k") == ({"a": 2}, 200.0)


def test_queue_is_ordered_and_persistent(tmp_path):
    p = tmp_path / "q.db"
    s = Store(p)
    a = s.queue_add("reminders_tasks", {"action": "create", "title": "a"}, 1.0)
    b = s.queue_add("reminders_tasks", {"action": "create", "title": "b"}, 2.0)
    s2 = Store(p)  # new connection = restart
    assert [q["id"] for q in s2.queue_pending()] == [a, b]
    s2.queue_mark(a, "done", result={"id": "REAL"})
    assert [q["id"] for q in s2.queue_pending()] == [b]
    s2.queue_mark(b, "failed", error="bad")
    st = s2.stats()
    assert st["pending"] == 0 and st["failed"] == 1 and st["done"] == 1


def test_idmap(tmp_path):
    s = Store(tmp_path / "q.db")
    s.idmap_put("queued-3", "REAL-ID")
    assert s.idmap_get("queued-3") == "REAL-ID" and s.idmap_get("queued-9") is None
