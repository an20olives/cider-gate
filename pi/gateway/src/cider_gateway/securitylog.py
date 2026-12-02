"""Append-only JSONL security log with size-based rotation. Never raises: logging must not break requests."""
import json
import os
import time
from pathlib import Path


class SecurityLog:
    def __init__(self, path, max_bytes=5_000_000, keep=3, clock=time.time):
        self.path, self.max_bytes, self.keep, self.clock = path, max_bytes, keep, clock

    def _rotate(self, p: Path):
        for i in range(self.keep, 0, -1):
            src = p if i == 1 else Path(f"{p}.{i - 1}")
            if src.exists():
                os.replace(src, Path(f"{p}.{i}"))

    def __call__(self, event: dict) -> None:
        try:
            p = Path(self.path)
            p.parent.mkdir(parents=True, exist_ok=True)
            if p.exists() and p.stat().st_size >= self.max_bytes:
                self._rotate(p)
            row = {"t": round(self.clock(), 3), **event}
            with p.open("a") as f:
                f.write(json.dumps(row, separators=(",", ":")) + "\n")
        except Exception:
            pass
