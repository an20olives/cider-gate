import json

import httpx

from cider_gateway.ratelimit import RateLimit
from cider_gateway.securitylog import SecurityLog


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


def make(tmp_path, status=200, **kw):
    log = SecurityLog(tmp_path / "access.jsonl", max_bytes=kw.pop("max_bytes", 1_000_000), keep=2)

    async def inner(scope, receive, send):
        if scope["type"] != "http":
            return
        await send({"type": "http.response.start", "status": status, "headers": []})
        await send({"type": "http.response.body", "body": b"x"})

    return RateLimit(inner, clock=Clock(), log=log, **kw), tmp_path / "access.jsonl"


def client(app, ip="9.9.9.9"):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(ip, 1)), base_url="http://t")


def rows(p):
    return [json.loads(l) for l in p.read_text().splitlines()]


async def test_logs_request_without_the_query_string(tmp_path):
    app, p = make(tmp_path, status=404)
    async with client(app) as c:
        await c.get("/approve/abc?t=SUPERSECRET&code=OAUTHCODE", headers={"user-agent": "curl/8"})
    text = p.read_text()
    assert "SUPERSECRET" not in text and "OAUTHCODE" not in text
    r = rows(p)[0]
    assert (r["ip"], r["method"], r["path"], r["status"], r["ua"]) == ("9.9.9.9", "GET", "/approve/abc", 404, "curl/8")
    assert "t" in r


async def test_throttle_is_logged_once_not_per_request(tmp_path):
    app, p = make(tmp_path, rate_per_min=60, burst=1)
    async with client(app) as c:
        for _ in range(20):
            await c.get("/x")
    ev = [r for r in rows(p) if r.get("event") == "throttled"]
    assert len(ev) == 1 and ev[0]["ip"] == "9.9.9.9"


async def test_block_is_logged_once_with_duration(tmp_path):
    app, p = make(tmp_path, status=404, rate_per_min=6000, burst=1000, fail_limit=3, block_seconds=600)
    async with client(app) as c:
        for _ in range(10):
            await c.get("/.env")
    ev = [r for r in rows(p) if r.get("event") == "blocked"]
    assert len(ev) == 1 and ev[0]["seconds"] == 600


async def test_logging_failure_never_breaks_requests(tmp_path):
    log = SecurityLog(tmp_path / "no" / "such" / "dir" / "x.jsonl")
    log.path = "/proc/definitely/not/writable"

    async def inner(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    async with client(RateLimit(inner, log=log)) as c:
        assert (await c.get("/x")).status_code == 200


def test_rotation_keeps_bounded_history(tmp_path):
    log = SecurityLog(tmp_path / "a.jsonl", max_bytes=300, keep=2)
    for i in range(60):
        log({"n": i, "pad": "x" * 40})
    files = sorted(p.name for p in tmp_path.iterdir())
    assert files == ["a.jsonl", "a.jsonl.1", "a.jsonl.2"]
    assert (tmp_path / "a.jsonl").stat().st_size <= 600
