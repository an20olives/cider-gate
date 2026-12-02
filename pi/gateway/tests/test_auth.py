import httpx
import pytest
from fastmcp.server.auth.auth import AccessToken

from cider_gateway.app import build_app
from cider_gateway.auth import AllowListVerifier, build_auth, is_allowed


def test_is_allowed_exact_case_insensitive():
    assert is_allowed("Me@Example.com", "me@example.com")
    assert not is_allowed("me@example.com.attacker.example", "me@example.com")
    assert not is_allowed("xme@example.com", "me@example.com")
    assert not is_allowed(None, "me@example.com")
    assert not is_allowed("", "me@example.com")


class Inner:
    required_scopes = ["openid"]

    def __init__(self, email, verified=True):
        self.email, self.verified = email, verified

    async def verify_token(self, token):
        return AccessToken(token=token, client_id="c", scopes=["openid"], expires_at=None,
                           claims={"email": self.email, "google_user_data": {"verified_email": self.verified}})


async def test_allowed_email_passes():
    v = AllowListVerifier(Inner("me@example.com"), "me@example.com")
    assert await v.verify_token("t") is not None


async def test_other_email_rejected():
    v = AllowListVerifier(Inner("other@example.com"), "me@example.com")
    assert await v.verify_token("t") is None


async def test_unverified_email_rejected():
    v = AllowListVerifier(Inner("me@example.com", verified=False), "me@example.com")
    assert await v.verify_token("t") is None


async def test_inner_rejection_propagates():
    class Dead(Inner):
        async def verify_token(self, token):
            return None

    assert await AllowListVerifier(Dead("me@example.com"), "me@example.com").verify_token("t") is None


@pytest.fixture
def secured(fake_mac, make_cfg):
    cfg = make_cfg(fake_mac)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=build_app(cfg, auth=build_auth(cfg))),
                             base_url="https://pi.example.ts.net")


async def test_unauthenticated_mcp_request_401(secured):
    async with secured as c:
        r = await c.post("/mcp", json={})
    assert r.status_code == 401
    assert "resource_metadata" in r.headers.get("www-authenticate", "")


async def test_dynamic_registration_endpoint_advertised(secured):
    async with secured as c:
        r = await c.get("/.well-known/oauth-authorization-server")
    assert r.status_code == 200
    meta = r.json()
    assert meta["registration_endpoint"].startswith("https://pi.example.ts.net/")
    assert "S256" in meta["code_challenge_methods_supported"]


async def test_production_app_requires_auth(fake_mac, make_cfg):
    from cider_gateway.app import make_app

    cfg = make_cfg(fake_mac)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=make_app(cfg)),
                                 base_url="https://pi.example.ts.net") as c:
        r = await c.post("/mcp", json={})
    assert r.status_code == 401
