"""Append-only JSONL audit log. Records tool, action and outcome only, never record contents."""
import json
from datetime import datetime, timezone
from pathlib import Path


def write(path, tool: str, action: str, outcome: str) -> None:
    row = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "tool": tool,
           "action": action, "outcome": outcome}
    p = Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass  # never block a request because logging failed
