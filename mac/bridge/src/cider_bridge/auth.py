"""Bearer-token ASGI middleware. Rejects before anything downstream runs."""
import hmac


class BearerAuth:
    def __init__(self, app, token: str):
        if not token:
            raise ValueError("token must not be empty")
        self.app = app
        self._token = token.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":  # lifespan etc.
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        value = headers.get(b"authorization", b"")
        scheme, _, presented = value.partition(b" ")
        if scheme.lower() == b"bearer" and hmac.compare_digest(presented, self._token):
            return await self.app(scope, receive, send)
        await send({"type": "http.response.start", "status": 401,
                    "headers": [(b"www-authenticate", b"Bearer"), (b"content-type", b"text/plain")]})
        await send({"type": "http.response.body", "body": b"unauthorized"})
