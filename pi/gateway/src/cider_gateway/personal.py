"""Everything personal (sender addresses, signatures, your own rules) lives in one TOML file that is never
published. Missing file = safe empty defaults: mail sending stays disabled until you configure a sender."""
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_PATH = "/etc/ciderpress/personal.toml"


@dataclass(frozen=True)
class Personal:
    senders: dict[str, str] = field(default_factory=dict)
    signatures: dict[str, str] = field(default_factory=dict)
    guide_path: str | None = None


def load_personal(path=None) -> Personal:
    p = Path(path or os.environ.get("CIDER_PERSONAL") or DEFAULT_PATH)
    try:
        data = tomllib.loads(p.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return Personal()
    mail = data.get("mail", {})
    senders = {k: v for k, v in mail.items() if isinstance(v, str)}
    return Personal(senders=senders, signatures=dict(mail.get("signatures", {})),
                    guide_path=(data.get("guide") or {}).get("path"))
