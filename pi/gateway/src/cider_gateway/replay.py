"""Replays queued writes, oldest first, once the Mac is back. At most once per op."""
import asyncio
import re
import sys

import httpx

from . import audit
from .offline import is_connect_failure

QID = re.compile(r"^queued-(\d+)$")


class _Blocked(Exception):
    pass


class Replayer:
    def __init__(self, store, call_mac, audit_path=None):
        self.store, self.call_mac, self.audit_path = store, call_mac, audit_path

    def _substitute(self, value):
        if isinstance(value, str):
            m = QID.match(value)
            if not m:
                return value
            real = self.store.idmap_get(value)
            if real:
                return real
            raise _Blocked(f"depends on {value}, which never completed")
        if isinstance(value, list):
            return [self._substitute(v) for v in value]
        if isinstance(value, dict):
            return {k: self._substitute(v) for k, v in value.items()}
        return value

    def _log(self, op, outcome):
        if self.audit_path:
            audit.write(self.audit_path, op["tool"], str(op["args"].get("action", "")), outcome)

    async def step(self):
        for op in self.store.queue_pending():
            try:
                args = self._substitute(op["args"])
            except _Blocked as e:
                self.store.queue_mark(op["id"], "failed", error=str(e))
                self._log(op, "replay-failed")
                continue
            try:
                result = await self.call_mac(op["tool"], args)
            except Exception as e:
                if is_connect_failure(e):
                    return  # Mac still away: keep everything pending, retry next tick
                unknown = isinstance(e, httpx.TransportError)
                msg = ("outcome unknown (connection dropped mid-request); check Reminders before redoing: " if unknown else "") + f"{type(e).__name__}: {str(e)[:200]}"
                self.store.queue_mark(op["id"], "failed", error=msg)
                self._log(op, "replay-failed")
                continue
            if args.get("action") == "create":
                recs = (result or {}).get("records") or []
                if recs and recs[0].get("id"):
                    self.store.idmap_put(f"queued-{op['id']}", recs[0]["id"])
            self.store.queue_mark(op["id"], "done", result=result)
            self._log(op, "replayed")

    async def run(self, interval=15):
        while True:
            try:
                await self.step()
            except Exception as e:  # never let the worker die
                print(f"replay error: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            await asyncio.sleep(interval)
