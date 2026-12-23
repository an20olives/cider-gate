"""Gateway config: plain settings from env, secrets from credential files (systemd LoadCredential)."""
import os
from dataclasses import dataclass, field
from pathlib import Path

from .personal import Personal, load_personal


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    mac_url: str
    public_url: str
    allowed_email: str
    mac_token: str = field(repr=False)
    google_client_id: str = field(repr=False)
    google_client_secret: str = field(repr=False)
    jwt_key: str = field(repr=False)
    port: int = 18443
    personal: Personal = field(default_factory=Personal)
    db_path: str = "/var/lib/ciderpress/queue.db"
    ntfy_topic: str = field(default="", repr=False)
    approval_origin: str = "https://approvals.example.ts.net:10003"  # tailnet-only approval app; set CIDER_APPROVAL_ORIGIN
    approval_port: int = 18444
    vapid_private_path: str = "/etc/ciderpress/vapid_private"


def _cred(cred_dir: Path, name: str) -> str:
    p = Path(cred_dir) / name
    try:
        v = p.read_text().strip()
    except OSError:
        raise ConfigError(f"missing credential file: {name}") from None
    if not v:
        raise ConfigError(f"empty credential file: {name}")
    return v


def _optional_cred(cred_dir, name):
    try:
        return (Path(cred_dir) / name).read_text().strip()
    except OSError:
        return ""


def load(env=None, cred_dir=None) -> Config:
    env = os.environ if env is None else env
    cred_dir = Path(cred_dir or env.get("CREDENTIALS_DIRECTORY", "/etc/ciderpress"))
    for k in ("CIDER_MAC_URL", "CIDER_PUBLIC_URL", "CIDER_ALLOWED_EMAIL"):
        if not env.get(k):
            raise ConfigError(f"missing setting: {k}")
    return Config(
        mac_url=env["CIDER_MAC_URL"],
        public_url=env["CIDER_PUBLIC_URL"].rstrip("/"),
        allowed_email=env["CIDER_ALLOWED_EMAIL"],
        mac_token=_cred(cred_dir, "mac_token"),
        google_client_id=_cred(cred_dir, "google_client_id"),
        google_client_secret=_cred(cred_dir, "google_client_secret"),
        jwt_key=_cred(cred_dir, "jwt_key"),
        ntfy_topic=_optional_cred(cred_dir, "ntfy_topic"),
        approval_origin=env.get("CIDER_APPROVAL_ORIGIN", "").rstrip("/") or Config.approval_origin,
        approval_port=int(env.get("CIDER_APPROVAL_PORT", "18444")),
        vapid_private_path=str(cred_dir / "vapid_private"),
        personal=load_personal(),
    )
