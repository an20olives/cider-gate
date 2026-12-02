"""The Reminders/Calendar rules shipped to every client. Your own version (clients, tags, signature habits)
comes from the path in personal.toml; otherwise the generic packaged example is used."""
from importlib.resources import files
from pathlib import Path

from .personal import Personal


def load_guide(personal: Personal | None = None) -> str:
    if personal and personal.guide_path:
        try:
            return Path(personal.guide_path).read_text(encoding="utf-8")
        except OSError:
            pass
    return files("cider_gateway").joinpath("reminders_system.example.md").read_text(encoding="utf-8")
