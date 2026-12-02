from cider_gateway.watch import Watcher


class Rig:
    def __init__(self, **kw):
        self.t, self.up, self.pending, self.failed, self.sent = 0.0, True, 0, 0, []
        self.w = Watcher(check=lambda: self.up, notify=lambda title, msg: self.sent.append((title, msg)),
                         pending=lambda: self.pending, failed=lambda: self.failed, clock=lambda: self.t,
                         down_after=1200, repeat_after=21600, **kw)

    def tick(self, advance=30):
        self.t += advance
        self.w.tick()


def test_short_blip_sends_nothing():
    r = Rig()
    r.up = False
    for _ in range(4):  # 2 minutes
        r.tick()
    r.up = True
    r.tick()
    assert r.sent == []


def test_alert_after_threshold_once_then_recovery():
    r = Rig()
    r.up, r.pending = False, 2
    for _ in range(50):  # 25 minutes
        r.tick()
    assert len(r.sent) == 1 and "offline" in r.sent[0][1].lower() and "2 change" in r.sent[0][1]
    r.up = True
    r.tick()
    assert len(r.sent) == 2 and "back online" in r.sent[1][1].lower()


def test_no_repeat_within_window_then_repeat():
    r = Rig()
    r.up = False
    for _ in range(60):
        r.tick()
    assert len(r.sent) == 1
    r.t += 21600
    r.tick()
    assert len(r.sent) == 2


def test_no_recovery_message_if_never_alerted():
    r = Rig()
    r.up = False
    r.tick(600)
    r.up = True
    r.tick()
    assert r.sent == []


def test_failed_queue_items_alert_once_per_increase():
    r = Rig()
    r.failed = 1
    r.tick()
    r.tick()
    assert len(r.sent) == 1 and "failed" in r.sent[0][1].lower()
    r.failed = 2
    r.tick()
    assert len(r.sent) == 2


def test_messages_contain_no_task_text():
    r = Rig()
    r.up, r.pending = False, 3
    r.tick(1500)
    assert all(len(m) < 160 for _, m in r.sent)
