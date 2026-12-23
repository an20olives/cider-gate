"""Run only the Shortcuts named in the allow-list. `open` ones run on request; `gated` ones need a passkey approval."""
from __future__ import annotations

import subprocess
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

CONFIG_PATH = Path.home() / "Library" / "Application Support" / "CiderPress" / "shortcuts.toml"
MAX_OUT, MAX_IN, TIMEOUT_S = 4000, 4000, 30

# Starting list, chosen by reading each Shortcut's actions. Edit shortcuts.toml to change; unlisted names are refused.
DEFAULTS = {
    "Home Off": ("open", "Turns off home accessories"),
    "Control Home": ("open", "Home accessory control"),
    "Start Timer": ("open", "Starts a timer"),
    "10 Min Timer": ("open", "Starts a 10 minute timer"),
    "Hand Off Playback": ("open", "Moves media playback between devices"),
    "Parked Car": ("open", "Shows where the car is parked"),
    "Morning Summary": ("open", "Summarises today's events and reminders"),
    "Reset Weekly Sprint": ("gated", "Removes reminders from the sprint list"),
}


class ShortcutError(Exception):
    pass


@dataclass(frozen=True)
class ShortcutsConfig:
    entries: dict  # name -> {"class": "open"|"gated", "note": str}


def load_config(path=CONFIG_PATH) -> ShortcutsConfig:
    p = Path(path)
    if not p.exists():
        return ShortcutsConfig({n: {"class": c, "note": note} for n, (c, note) in DEFAULTS.items()})
    raw = tomllib.loads(p.read_text()).get("shortcuts", {})
    out = {}
    for name, v in raw.items():
        if v.get("class") not in ("open", "gated"):
            raise ShortcutError(f"shortcut {name!r} needs class = \"open\" or \"gated\"")
        out[name] = {"class": v["class"], "note": str(v.get("note", ""))}
    return ShortcutsConfig(out)


def list_allowed(cfg: ShortcutsConfig) -> list[dict]:
    return [{"name": n, "class": v["class"], "note": v["note"]} for n, v in sorted(cfg.entries.items())]


def _run_cli(name: str, input_path: str | None, output_path: str) -> tuple[int, str]:
    cmd = ["/usr/bin/shortcuts", "run", name, "--output-path", output_path]
    if input_path:
        cmd += ["--input-path", input_path]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_S, stdin=subprocess.DEVNULL)
    return r.returncode, r.stderr


def run(cfg: ShortcutsConfig, name: str, text: str | None = None, want: str = "open", runner=None) -> dict:
    entry = cfg.entries.get(name)
    if entry is None:
        raise ShortcutError("That shortcut is not on the allow-list.")
    if entry["class"] != want:
        raise ShortcutError("That shortcut needs passkey approval." if entry["class"] == "gated" else "That shortcut is not a gated one.")
    if text is not None and len(text) > MAX_IN:
        raise ShortcutError(f"input is too long ({MAX_IN} characters max)")
    with tempfile.TemporaryDirectory() as d:
        inp = None
        if text:
            inp = str(Path(d) / "input.txt")
            Path(inp).write_text(text)
        out = str(Path(d) / "output.txt")
        try:
            code, err = (runner or _run_cli)(name, inp, out)
        except subprocess.TimeoutExpired as e:
            raise ShortcutError(f"shortcut did not finish within {TIMEOUT_S}s") from e
        if code != 0:
            raise ShortcutError((err or "shortcut failed").strip()[:300])
        o = Path(out)
        output = o.read_text(errors="replace") if o.exists() else ""
    return {"name": name, "output": output[:MAX_OUT], "truncated": len(output) > MAX_OUT}
