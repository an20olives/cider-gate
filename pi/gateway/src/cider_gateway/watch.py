"""Alerts (ntfy push) when the Mac stays offline or queued changes fail. Messages never contain task text."""
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from .store import Store


class Watcher:
    def __init__(self, check, notify, pending, failed, clock=time.time, down_after=1200, repeat_after=21600):
        self.check, self.notify, self.pending, self.failed, self.clock = check, notify, pending, failed, clock
        self.down_after, self.repeat_after = down_after, repeat_after
        self.down_since = None
        self.alerted_at = None
        self.failed_alerted = 0

    def tick(self):
        now = self.clock()
        if self.check():
            if self.alerted_at is not None:
                self.notify("Cider Press", "The Mac is back online. Queued changes are being applied.")
            self.down_since = self.alerted_at = None
            n = self.failed()
            if n > self.failed_alerted:
                self.notify("Cider Press", f"{n} queued change(s) failed to apply. Ask Claude for the queue status.")
            self.failed_alerted = n
            return
        if self.down_since is None:
            self.down_since = now
        if now - self.down_since >= self.down_after and (
                self.alerted_at is None or now - self.alerted_at >= self.repeat_after):
            mins = int((now - self.down_since) // 60)
            self.notify("Cider Press", f"The Mac has been offline for {mins} min. {self.pending()} change(s) queued.")
            self.alerted_at = now


def bridge_up(mac_url: str, timeout=6) -> bool:
    """Up = the bridge answers at all (401 without a token is the healthy answer)."""
    req = urllib.request.Request(mac_url, data=b"{}", method="POST", headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=timeout)
        return True
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False


def make_notifier(topic):
    def notify(title, msg, click=None):
        print(f"ALERT: {title}: {msg}", file=sys.stderr, flush=True)
        if not topic:
            return
        req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=msg.encode(), method="POST",
                                     headers={"Title": title, "Priority": "high",
                                              **({"Click": click, "Actions": f"view, Review and approve, {click}"} if click else {})})
        try:
            urllib.request.urlopen(req, timeout=10)
        except Exception as e:
            print(f"ntfy send failed: {type(e).__name__}", file=sys.stderr, flush=True)

    return notify


def main():
    mac_url = os.environ["CIDER_MAC_URL"]
    cred = Path(os.environ.get("CREDENTIALS_DIRECTORY", "/etc/ciderpress"))
    try:
        topic = (cred / "ntfy_topic").read_text().strip()
    except OSError:
        topic = ""
        print("no ntfy_topic credential: alerts go to the log only", file=sys.stderr, flush=True)
    store = Store(os.environ.get("CIDER_DB", "/var/lib/ciderpress/queue.db"))
    w = Watcher(check=lambda: bridge_up(mac_url), notify=make_notifier(topic),
                pending=lambda: store.stats()["pending"], failed=lambda: store.stats()["failed"])
    while True:
        try:
            w.tick()
        except Exception as e:
            print(f"watch error: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        time.sleep(30)


if __name__ == "__main__":
    main()
