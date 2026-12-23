"""Mac-held trust root: enrolled passkeys and spent approval nonces."""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path


class TrustError(Exception):
    pass


def _read(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as e:
        raise TrustError(f"{path} is unreadable or corrupt: {e}") from e


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        os.chmod(tmp, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


class TrustStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def _all(self) -> list[dict]:
        return _read(self.path, [])

    def list(self) -> list[dict]:
        return self._all()

    def get(self, credential_id: str) -> dict | None:
        return next((d for d in self._all() if d["credential_id"] == credential_id), None)

    def armed(self) -> bool:
        return bool(self._all())

    def add(self, credential_id: str, public_key_b64: str, label: str, now: float) -> None:
        items = self._all()
        if any(d["credential_id"] == credential_id or d["label"] == label for d in items):
            raise ValueError("credential or label already enrolled")
        items.append({"credential_id": credential_id, "public_key_b64": public_key_b64,
                      "label": label, "added_at": now})
        _write(self.path, items)

    def remove(self, label: str) -> bool:
        items = self._all()
        kept = [d for d in items if d["label"] != label]
        if len(kept) == len(items):
            return False
        _write(self.path, kept)
        return True


class SpentStore:
    def __init__(self, path: Path, clock=time.time):
        self.path = Path(path)
        self.clock = clock

    def spend(self, key: str, expires_at: float) -> bool:
        now = self.clock()
        data = {k: v for k, v in _read(self.path, {}).items() if v > now}
        if key in data:
            return False
        data[key] = expires_at
        _write(self.path, data)
        return True
