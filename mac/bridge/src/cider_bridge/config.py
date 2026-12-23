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
    host: str
    port: int
    token: str = field(repr=False)
    upstream: list[str]
    mail_upstream: list[str] | None = None
    origin: str = ""  # approval app origin, e.g. https://pi.example.ts.net:10003; empty = approvals refused
    trust_path: str = ""
    spent_path: str = ""
    audit_path: str = ""


def keychain_token() -> str | None:
    r = subprocess.run(
        ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", KEYCHAIN_ACCOUNT, "-w"],
        capture_output=True, text=True,
    )
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def approval_paths() -> dict:
    support = os.path.expanduser("~/Library/Application Support/CiderPress")
    return {"trust_path": f"{support}/passkeys.json", "spent_path": f"{support}/spent.json",
            "audit_path": os.path.expanduser("~/Library/Logs/CiderPress/approvals.jsonl")}


APPROVAL_ORIGIN_FILE = "~/Library/Application Support/CiderPress/approval_origin"


def approval_origin(env=None) -> str:
    """The approval app's https origin: env var, else the file written by mac/scripts/install.sh."""
    env = os.environ if env is None else env
    if env.get("CIDER_APPROVAL_ORIGIN"):
        return env["CIDER_APPROVAL_ORIGIN"].rstrip("/")
    try:
        with open(os.path.expanduser(APPROVAL_ORIGIN_FILE)) as f:
            return f.read().strip().rstrip("/")
    except OSError:
        return ""


def load(env=None, keychain_reader=keychain_token) -> Config:
    env = os.environ if env is None else env
    token = env.get("CIDER_BRIDGE_TOKEN") or keychain_reader()
    if not token:
        raise ConfigError("no bridge token: set CIDER_BRIDGE_TOKEN or run mac/scripts/install.sh")
    if len(token) < MIN_TOKEN_LEN:
        raise ConfigError(f"bridge token must be at least {MIN_TOKEN_LEN} characters")
    return Config(
        host="127.0.0.1", port=8765, token=token, upstream=list(UPSTREAM), mail_upstream=list(MAIL_UPSTREAM),
        origin=approval_origin(env),
        **approval_paths(),
    )
