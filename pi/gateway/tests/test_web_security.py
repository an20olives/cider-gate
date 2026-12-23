import httpx
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from cider_gateway.web_security import GuardMiddleware, new_nonce, security_headers

HOST = "pi.example.ts.net"


def client():
    app = GuardMiddleware(Starlette(routes=[Route("/", lambda r: PlainTextResponse("ok"))]), HOST)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://x")


async def test_right_host_passes_with_or_without_port():
    async with client() as c:
        assert (await c.get("/", headers={"host": HOST})).status_code == 200
        assert (await c.get("/", headers={"host": HOST + ":10003"})).status_code == 200


async def test_funnel_header_and_wrong_host_forbidden():
    async with client() as c:
        assert (await c.get("/", headers={"host": HOST, "Tailscale-Funnel-Request": "?1"})).status_code == 403
        assert (await c.get("/", headers={"host": "evil.example"})).status_code == 403
        assert (await c.get("/", headers={"host": "127.0.0.1:18444"})).status_code == 403


def test_headers():
    n = new_nonce()
    h = security_headers(n)
    csp = h["Content-Security-Policy"]
    assert f"'nonce-{n}'" in csp and "script-src 'self'" in csp and "frame-ancestors 'none'" in csp and "default-src 'none'" in csp
    assert h["Cache-Control"] == "no-store" and h["X-Content-Type-Options"] == "nosniff"
    assert new_nonce() != n
