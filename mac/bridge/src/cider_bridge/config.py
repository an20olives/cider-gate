"""Bridge configuration: port, upstream command, bearer token (env or Keychain)."""
import os
import subprocess
from dataclasses import dataclass, field

KEYCHAIN_SERVICE = "cider-press"
KEYCHAIN_ACCOUNT = "bridge-token"
MIN_TOKEN_LEN = 32
UPSTREAM = ["npx", "-y", "mcp-server-apple-events@1.6.2"]
MAIL_UPSTREAM = ["npx", "-y", "apple-mail-mcp@2.20.67"]


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    host: str  # "" = resolve the Tailscale IPv4 at startup
    port: int
    token: str = field(repr=False)
    upstream: list[str]
    mail_upstream: list[str] | None = None


def keychain_token() -> str | None:
    r = subprocess.run(
        ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", KEYCHAIN_ACCOUNT, "-w"],
        capture_output=True, text=True,
    )
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def load(env=None, keychain_reader=keychain_token) -> Config:
    env = os.environ if env is None else env
    token = env.get("CIDER_BRIDGE_TOKEN") or keychain_reader()
    if not token:
        raise ConfigError("no bridge token: set CIDER_BRIDGE_TOKEN or run mac/scripts/install.sh")
    if len(token) < MIN_TOKEN_LEN:
        raise ConfigError(f"bridge token must be at least {MIN_TOKEN_LEN} characters")
    return Config(host="", port=8765, token=token, upstream=list(UPSTREAM), mail_upstream=list(MAIL_UPSTREAM))
