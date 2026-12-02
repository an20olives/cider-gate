"""Outermost ASGI guard for the public endpoint: per-IP rate, scanner blocking, body cap, concurrency cap."""
import math
import time
from collections import OrderedDict

FAIL_STATUSES = {400, 401, 403, 404, 405, 422}
MAX_TRACKED_IPS = 10_000


class _Peer:
    __slots__ = ("tokens", "last", "fails", "window_start", "blocked_until", "throttle_logged")

    def __init__(self, tokens, now):
        self.tokens, self.last = tokens, now
        self.fails, self.window_start, self.blocked_until, self.throttle_logged = 0, now, 0.0, -1e9


class RateLimit:
    def __init__(self, app, rate_per_min=120, burst=60, fail_limit=20, fail_window=60.0,
                 block_seconds=600, max_body=1_048_576, max_concurrent=40, clock=time.monotonic, log=None):
        self.app, self.clock, self.log = app, clock, log
        self.rate, self.burst = rate_per_min / 60.0, burst
        self.fail_limit, self.fail_window, self.block_seconds = fail_limit, fail_window, block_seconds
        self.max_body, self.max_concurrent = max_body, max_concurrent
        self.active = 0
        self.peers: OrderedDict[str, _Peer] = OrderedDict()

    def _peer(self, ip, now):
        p = self.peers.get(ip)
        if p is None:
            p = self.peers[ip] = _Peer(self.burst, now)
            while len(self.peers) > MAX_TRACKED_IPS:
                self.peers.popitem(last=False)
        else:
            self.peers.move_to_end(ip)
        return p

    @staticmethod
    async def _reject(send, status, text, retry_after=None):
        headers = [(b"content-type", b"text/plain")]
        if retry_after is not None:
            headers.append((b"retry-after", str(max(1, math.ceil(retry_after))).encode()))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": text})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        now = self.clock()
        ip = (scope.get("client") or ("unknown", 0))[0]
        p = self._peer(ip, now)

        if p.blocked_until > now:
            return await self._reject(send, 429, b"too many requests", p.blocked_until - now)
        p.tokens = min(self.burst, p.tokens + (now - p.last) * self.rate)
        p.last = now
        if p.tokens < 1:
            if now - p.throttle_logged > 60:  # once a minute per address, not per request
                p.throttle_logged = now
                self._emit({"ip": ip, "event": "throttled"})
            return await self._reject(send, 429, b"too many requests", (1 - p.tokens) / self.rate)
        p.tokens -= 1

        length = dict(scope.get("headers", [])).get(b"content-length")
        if length and length.isdigit() and int(length) > self.max_body:
            return await self._reject(send, 413, b"request too large")
        if self.active >= self.max_concurrent:
            return await self._reject(send, 503, b"busy", 5)

        received = 0
        too_big = False

        async def guarded_receive():
            nonlocal received, too_big
            m = await receive()
            received += len(m.get("body", b""))
            if received > self.max_body:
                too_big = True
                return {"type": "http.disconnect"}
            return m

        async def tracked_send(m):
            if m["type"] == "http.response.start":
                self._note_status(p, m["status"], self.clock(), ip)
                self._emit({"ip": ip, "method": scope.get("method", ""), "path": str(scope.get("path", ""))[:200],
                            "status": m["status"], "ua": self._ua(scope)})
            await send(m)

        self.active += 1
        try:
            await self.app(scope, guarded_receive, tracked_send)
        finally:
            self.active -= 1

    def _emit(self, event):
        if self.log:
            try:
                self.log(event)
            except Exception:
                pass

    @staticmethod
    def _ua(scope):
        return dict(scope.get("headers", [])).get(b"user-agent", b"").decode("latin-1")[:80]

    def _note_status(self, p, status, now, ip=""):
        if status not in FAIL_STATUSES:
            return
        if now - p.window_start > self.fail_window:
            p.fails, p.window_start = 0, now
        p.fails += 1
        if p.fails >= self.fail_limit:
            p.blocked_until = now + self.block_seconds
            self._emit({"ip": ip, "event": "blocked", "seconds": self.block_seconds})
            p.fails, p.window_start = 0, now
