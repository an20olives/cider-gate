"""Native Apple Reminders tags, via the `event` CLI with its AdvancedReminderEdit Shortcut enabled.

The stock apple-events server always passes --no-shortcuts and stores tags as text in the notes.
This runs the same bundled `event` binary WITHOUT that flag, from inside the CiderPress.app
process tree (which owns the Reminders permission)."""
import json
import os
import re
import subprocess
from pathlib import Path

ID_RE = re.compile(r"^[0-9A-Fa-f-]{8,64}$")
TAG_RE = re.compile(r"^[^\s,\-][^,\n\r]{0,39}$")
TIMEOUT_S = 90


def build_update_args(reminder_id: str, tags: list[str]) -> list[str]:
    if not ID_RE.match(reminder_id or ""):
        raise ValueError("invalid reminder id")
    if any(not TAG_RE.match(t or "") for t in tags):  # [] = clear all native tags
        raise ValueError("tags must be 1-40 chars, no commas/newlines, not starting with '-'")
    return ["reminders", "update", "--id", reminder_id, "--tags", ",".join(tags), "--json"]


def find_event_binary(env=None, cache_root=None) -> str:
    env = os.environ if env is None else env
    if env.get("CIDER_EVENT_BIN"):
        return env["CIDER_EVENT_BIN"]
    root = Path(cache_root) if cache_root else Path.home() / ".npm" / "_npx"
    found = sorted(root.glob("*/node_modules/mcp-server-apple-events/bin/event"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    if not found:
        raise FileNotFoundError("event binary not found; run the apple-events server once via npx")
    return str(found[0])


def parse_output(stdout: str) -> dict:
    """Always a dict: the Shortcut may print stray values ("Friday", -1) around the JSON document."""
    text = stdout.strip()
    candidates = [text] + list(reversed(text.splitlines()))
    for c in candidates:
        try:
            v = json.loads(c)
        except json.JSONDecodeError:
            continue
        if isinstance(v, dict):
            return v
    return {"ok": True, "output": text[:300]}


def set_native_tags(reminder_id: str, tags: list[str]) -> dict:
    args = build_update_args(reminder_id, tags)
    r = subprocess.run([find_event_binary(), *args], capture_output=True, text=True, timeout=TIMEOUT_S)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:300] or "event failed")
    return parse_output(r.stdout)
