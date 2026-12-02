"""Google sign-in via FastMCP's OAuth proxy, restricted to one verified email."""
from fastmcp.server.auth.providers.google import GoogleProvider

from .config import Config

SCOPES = ["openid", "https://www.googleapis.com/auth/userinfo.email"]


def is_allowed(email: str | None, allowed: str) -> bool:
    return bool(email) and email.strip().lower() == allowed.strip().lower()


class AllowListVerifier:
    """Wraps a token verifier; only the allowed, Google-verified email gets through. Runs on every request."""

    def __init__(self, inner, allowed_email: str):
        self._inner, self._allowed = inner, allowed_email
        self.required_scopes = inner.required_scopes

    async def verify_token(self, token: str):
        access = await self._inner.verify_token(token)
        if access is None:
            return None
        claims = access.claims or {}
        user = claims.get("google_user_data") or {}
        if user.get("verified_email") is not True or not is_allowed(claims.get("email"), self._allowed):
            return None
        return access


def build_auth(cfg: Config) -> GoogleProvider:
    provider = GoogleProvider(
        client_id=cfg.google_client_id,
        client_secret=cfg.google_client_secret,
        base_url=cfg.public_url,
        required_scopes=SCOPES,
        jwt_signing_key=cfg.jwt_key,
    )
    # Persistent, encrypted client/token store: set FASTMCP_HOME=/var/lib/ciderpress in the service.
    provider._token_validator = AllowListVerifier(provider._token_validator, cfg.allowed_email)
    return provider
