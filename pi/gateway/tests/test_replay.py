import httpx
import pytest

from cider_gateway.replay import Replayer
from cider_gateway.store import Store


class FakeMac:
    def __init__(self):
        self.up, self.calls, self.n = True, [], 0

    async def __call__(self, tool, args):
        if not self.up:
            raise httpx.ConnectError("down")
        self.calls.append((tool, dict(args)))
        if args.get("title") == "BAD":
            raise ValueError("Mac rejected it")
        if args.get("action") == "create":
            self.n += 1
            return {"records": [{"id": f"REAL-{self.n}"}]}
        return {"records": [{"id": args.get("id")}]}


@pytest.fixture
def parts(tmp_path):
    s, m = Store(tmp_path / "q.db"), FakeMac()
    return s, m, Replayer(s, m, audit_path=str(tmp_path / "audit.jsonl"))


async def test_replays_in_order_and_marks_done(parts):
    s, m, rp = parts
    s.queue_add("reminders_tasks", {"action": "create", "title": "a"}, 1)
    s.queue_add("reminders_tasks", {"action": "create", "title": "b"}, 2)
    await rp.step()
    assert [c[1]["title"] for c in m.calls] == ["a", "b"] and s.stats()["pending"] == 0 and s.stats()["done"] == 2


async def test_mac_still_down_leaves_queue_intact(parts):
    s, m, rp = parts
    m.up = False
    s.queue_add("reminders_tasks", {"action": "create", "title": "a"}, 1)
    await rp.step()
    assert s.stats()["pending"] == 1
    m.up = True
    await rp.step()
    assert s.stats()["pending"] == 0


async def test_queued_ids_are_substituted_after_create(parts):
    s, m, rp = parts
    q1 = s.queue_add("reminders_tasks", {"action": "create", "title": "a"}, 1)
    s.queue_add("reminders_tasks", {"action": "update", "id": f"queued-{q1}", "completed": True}, 2)
    await rp.step()
    assert m.calls[1][1]["id"] == "REAL-1"


async def test_rejected_op_is_failed_not_retried_and_does_not_block_others(parts):
    s, m, rp = parts
    s.queue_add("reminders_tasks", {"action": "create", "title": "BAD"}, 1)
    s.queue_add("reminders_tasks", {"action": "create", "title": "good"}, 2)
    await rp.step()
    st = s.stats()
    assert st["failed"] == 1 and st["done"] == 1 and st["pending"] == 0
    await rp.step()
    assert len(m.calls) == 2


async def test_dependent_of_failed_create_fails(parts):
    s, m, rp = parts
    q1 = s.queue_add("reminders_tasks", {"action": "create", "title": "BAD"}, 1)
    s.queue_add("reminders_tasks", {"action": "update", "id": f"queued-{q1}"}, 2)
    await rp.step()
    assert s.stats()["failed"] == 2 and len(m.calls) == 1
