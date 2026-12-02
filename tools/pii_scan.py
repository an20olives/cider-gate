"""Fail-closed scanner for anything personal or secret. Never prints the matched value, only file:line and category.
Private markers (names, numbers, hosts) live in personal/pii_markers.txt, which is never published."""
import re
import sys
from pathlib import Path

SAFE_EMAIL_DOMAINS = ("example.com", "example.org", "example.net", ".example", ".test", ".invalid", ".localhost")
PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})"),
    "phone": re.compile(r"(?<![\d.])(?:\+?1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}(?![\d.])|(?<!\d)\d{10}(?!\d)"),
    "network": re.compile(r"\b(?:192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)\b|[A-Za-z0-9-]+\.ts\.net"),
    "path": re.compile(r"/Users/(?!<)[A-Za-z0-9._-]+|/home/(?!<)[A-Za-z0-9._-]+"),
    "secret": re.compile(r"GOCSPX-[A-Za-z0-9_-]{10,}|\d{9,}-[a-z0-9]{20,}\.apps\.googleusercontent\.com|\bcider-[0-9a-f]{20,}\b|\b[0-9a-f]{64}\b"),
}
SKIP_FILES = {"uv.lock", "package-lock.json"}
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache"}


def _fictional_phone(s: str) -> bool:
    return bool(re.search(r"555[ .-]?01\d\d|555[ .-]?010", s)) or "555" in re.sub(r"\D", "", s)[:6] + re.sub(r"\D", "", s)[-7:-4]


def scan_text(text, name, markers=()):
    out = []
    low_markers = [m.lower() for m in markers if m.strip()]
    for i, line in enumerate(text.splitlines(), 1):
        low = line.lower()
        for cat, rx in PATTERNS.items():
            for m in rx.finditer(line):
                if cat == "email" and m.group(1).lower().endswith(SAFE_EMAIL_DOMAINS):
                    continue
                if cat == "network" and m.group(0).lower().endswith("example.ts.net"):
                    continue
                if cat == "phone" and _fictional_phone(m.group(0)):
                    continue
                out.append({"file": name, "line": i, "category": cat})
        for mk in low_markers:
            if mk in low:
                out.append({"file": name, "line": i, "category": "marker"})
    return out


def scan_tree(root, markers):
    root, found = Path(root), []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.name in SKIP_FILES or any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        try:
            data = p.read_bytes()
            if b"\x00" in data[:4096]:
                continue
            text = data.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        found += scan_text(text, str(p.relative_to(root)), markers)
    return found


def load_markers(path):
    p = Path(path)
    return [l.strip() for l in p.read_text().splitlines() if l.strip() and not l.startswith("#")] if p.exists() else []


def main(argv):
    root = argv[1] if len(argv) > 1 else "."
    markers = load_markers(argv[2] if len(argv) > 2 else Path(__file__).resolve().parent.parent / "personal" / "pii_markers.txt")
    found = scan_tree(root, markers)
    for f in found:
        print(f"{f['file']}:{f['line']}  [{f['category']}]")
    print(f"{len(found)} finding(s)" if found else "clean: no personal markers found")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
