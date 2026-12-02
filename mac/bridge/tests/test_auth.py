import httpx
import pytest

from cider_bridge.auth import BearerAuth


async def dummy_app(scope, receive, send):
    assert scope["type"] == "http"
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"ok"})


def client(token="s3cret"):
    app = BearerAuth(dummy_app, token)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def test_missing_token_401():
    async with client() as c:
        r = await c.get("/mcp")
    assert r.status_code == 401


async def test_wrong_token_401():
    async with client() as c:
        r = await c.get("/mcp", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401


async def test_non_bearer_scheme_401():
    async with client() as c:
        r = await c.get("/mcp", headers={"Authorization": "Basic s3cret"})
    assert r.status_code == 401


async def test_right_token_passes():
    async with client() as c:
        r = await c.get("/mcp", headers={"Authorization": "Bearer s3cret"})
    assert r.status_code == 200 and r.text == "ok"


def test_empty_token_refused_at_construction():
    with pytest.raises(ValueError):
        BearerAuth(dummy_app, "")
