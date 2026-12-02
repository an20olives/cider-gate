import asyncio

import httpx
import pytest

from cider_gateway.ratelimit import RateLimit


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(status=200, **kw):
    clock = Clock()
    calls = {"n": 0}

    async def inner(scope, receive, send):
        if scope["type"] != "http":
            return
        calls["n"] += 1
        body = b""
        while True:
            m = await receive()
            body += m.get("body", b"")
            if not m.get("more_body"):
                break
        await send({"type": "http.response.start", "status": status, "headers": []})
        await send({"type": "http.response.body", "body": b"x"})

    app = RateLimit(inner, clock=clock, **kw)
    return app, clock, calls


def client(app, ip="1.2.3.4"):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(ip, 5555)), base_url="http://t")


async def test_allows_under_limit():
    app, _, calls = make(rate_per_min=60, burst=5)
    async with client(app) as c:
        codes = [(await c.get("/x")).status_code for _ in range(5)]
    assert codes == [200] * 5 and calls["n"] == 5


async def test_over_rate_gets_429_with_retry_after():
    app, clock, calls = make(rate_per_min=60, burst=3)
    async with client(app) as c:
        codes = [(await c.get("/x")).status_code for _ in range(5)]
        r = await c.get("/x")
    assert codes[:3] == [200] * 3 and codes[3] == 429
    assert int(r.headers["retry-after"]) >= 1
    assert calls["n"] == 3  # limited requests never reach the app


async def test_refills_over_time():
    app, clock, _ = make(rate_per_min=60, burst=1)
    async with client(app) as c:
        assert (await c.get("/x")).status_code == 200
        assert (await c.get("/x")).status_code == 429
        clock.t += 2
        assert (await c.get("/x")).status_code == 200


async def test_limits_are_per_ip():
    app, _, _ = make(rate_per_min=60, burst=1)
    async with client(app, "1.1.1.1") as a, client(app, "2.2.2.2") as b:
        assert (await a.get("/x")).status_code == 200
        assert (await a.get("/x")).status_code == 429
        assert (await b.get("/x")).status_code == 200


async def test_repeated_failures_block_ip_temporarily():
    app, clock, _ = make(status=404, rate_per_min=6000, burst=1000, fail_limit=5, block_seconds=600)
    async with client(app) as c:
        codes = [(await c.get("/.env")).status_code for _ in range(8)]
        assert codes[:5] == [404] * 5 and set(codes[5:]) == {429}
        clock.t += 601
        assert (await c.get("/.env")).status_code == 404  # block expired


async def test_successes_do_not_count_as_failures():
    app, _, _ = make(status=200, rate_per_min=6000, burst=1000, fail_limit=3)
    async with client(app) as c:
        assert all([(await c.get("/x")).status_code == 200 for _ in range(10)])


async def test_oversized_body_rejected_413():
    app, _, calls = make(max_body=100)
    async with client(app) as c:
        r = await c.post("/x", content=b"a" * 500)
    assert r.status_code == 413 and calls["n"] == 0


async def test_concurrency_cap_503():
    gate = asyncio.Event()

    async def slow(scope, receive, send):
        if scope["type"] != "http":
            return
        await gate.wait()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    app = RateLimit(slow, max_concurrent=1, rate_per_min=6000, burst=1000)
    async with client(app, "1.1.1.1") as a, client(app, "2.2.2.2") as b:
        first = asyncio.create_task(a.get("/x"))
        await asyncio.sleep(0.05)
        assert (await b.get("/x")).status_code == 503
        gate.set()
        assert (await first).status_code == 200


async def test_lifespan_passes_through():
    seen = []

    async def inner(scope, receive, send):
        seen.append(scope["type"])

    app = RateLimit(inner)
    await app({"type": "lifespan"}, None, None)
    assert seen == ["lifespan"]


async def test_production_app_is_rate_limited(fake_mac, make_cfg):
    from cider_gateway.app import make_app

    cfg = make_cfg(fake_mac)
    app = make_app(cfg)
    async with client(app) as c:
        codes = [(await c.post("/mcp", json={})).status_code for _ in range(200)]
    assert 429 in codes
