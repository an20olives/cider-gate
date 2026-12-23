"""Request guards and security headers for the tailnet-only approval app."""
import secrets

from starlette.responses import PlainTextResponse


def new_nonce() -> str:
    return secrets.token_urlsafe(16)


def security_headers(nonce: str) -> dict:
    return {
        "Content-Security-Policy": ("default-src 'none'; script-src 'self' 'nonce-%s'; style-src 'self' 'nonce-%s'; "
                                    "connect-src 'self'; img-src 'self'; manifest-src 'self'; worker-src 'self'; "
                                    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'") % (nonce, nonce),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store",
    }


class GuardMiddleware:
    """Refuse anything that came through Funnel or carries an unexpected Host header."""

    def __init__(self, app, allowed_host: str):
        self.app, self.allowed = app, allowed_host.lower()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            h = {k.decode().lower(): v.decode("latin1") for k, v in scope["headers"]}
            host = h.get("host", "").lower().rsplit(":", 1)[0] if h.get("host", "").count(":") == 1 else h.get("host", "").lower()
            if "tailscale-funnel-request" in h or host != self.allowed:
                await PlainTextResponse("Forbidden", status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)


class SameOriginPosts:
    """Browsers attach Origin to cross-site POSTs; refuse any POST that isn't from our own page."""

    def __init__(self, app, origin: str):
        self.app, self.origin = app, origin.rstrip("/")

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "POST":
            h = {k.decode().lower(): v.decode("latin1") for k, v in scope["headers"]}
            origin = h.get("origin")
            if (origin is not None and origin.rstrip("/") != self.origin) or h.get("sec-fetch-site") == "cross-site":
                await PlainTextResponse("Forbidden", status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)
