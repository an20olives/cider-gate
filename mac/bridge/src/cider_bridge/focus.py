"""Current Focus mode, read from the Do Not Disturb database files. Read-only."""
import json
from pathlib import Path

DB = Path.home() / "Library" / "DoNotDisturb" / "DB"


def _load(name, base):
    return json.loads((Path(base) / name).read_text())["data"][0]


def status(base=DB) -> dict:
    try:
        records = _load("Assertions.json", base).get("storeAssertionRecords", [])
        names = {k: (v.get("mode") or {}).get("name") for k, v in
                 _load("ModeConfigurations.json", base).get("modeConfigurations", {}).items()}
    except (OSError, ValueError, KeyError, IndexError):
        return {"active": None, "mode": None, "note": "Focus state is not readable (may need Full Disk Access for CiderPress)."}
    if not records:
        # Observed: the Mac's file can stay empty while a Focus is on (e.g. set on another device), so "none" is not certain.
        return {"active": False, "mode": None, "note": "No Focus recorded on this Mac; one set elsewhere may not appear."}
    ident = (records[0].get("assertionDetails") or {}).get("assertionDetailsModeIdentifier")
    return {"active": True, "mode": names.get(ident) or ident}
