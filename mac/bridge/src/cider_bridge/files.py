"""Files inside allow-listed roots only. Text read/write, move, and delete-to-Trash. Never outside a root."""
from __future__ import annotations

import os
import tempfile
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CLOUD = Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
CONFIG_PATH = Path.home() / "Library" / "Application Support" / "CiderPress" / "files.toml"
TEXT_EXT = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".html", ".htm", ".log", ".ini", ".toml"}
MAX_READ, MAX_WRITE, MAX_SCAN_FILES = 200_000, 1_000_000, 5000


class FileError(Exception):
    pass


@dataclass(frozen=True)
class FilesConfig:
    roots: list[Path] = field(default_factory=lambda: [CLOUD / "Documents", CLOUD / "Desktop"])


def load_config(path=CONFIG_PATH) -> FilesConfig:
    p = Path(path)
    if not p.exists():
        return FilesConfig()
    roots = tomllib.loads(p.read_text()).get("roots") or []
    return FilesConfig([Path(os.path.expanduser(r)) for r in roots])


def _real_roots(cfg):
    return [Path(os.path.realpath(r)) for r in cfg.roots]


def _inside(p: Path, roots) -> Path | None:
    for r in roots:
        try:
            p.relative_to(r)
            return r
        except ValueError:
            continue
    return None


def resolve(cfg: FilesConfig, path: str, *, must_exist: bool = True) -> Path:
    """The only path gate. Returns a real path inside a root; refuses `..` escapes, symlink escapes and hidden names."""
    if not path or "\x00" in path:
        raise FileError("invalid path")
    roots = _real_roots(cfg)
    raw = Path(os.path.expanduser(path))
    if not raw.is_absolute():
        raise FileError("use an absolute path inside one of the allowed folders")
    if must_exist:
        real = Path(os.path.realpath(raw))
    else:  # new file: the parent must resolve inside a root and the final name must be plain
        real = Path(os.path.realpath(raw.parent)) / raw.name
        if raw.is_symlink():
            raise FileError("refusing to write through a symlink")
    root = _inside(real, roots)
    if root is None:
        raise FileError("path is outside the allowed folders")
    if any(part.startswith(".") for part in real.relative_to(root).parts):
        raise FileError("hidden files and folders are not accessible")
    if must_exist and not real.exists():
        raise FileError("not found (if it lives in iCloud it may not be downloaded yet)")
    return real


def _is_text(p: Path) -> bool:
    return p.suffix.lower() in TEXT_EXT


def _iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ts))


def _snippet(text: str, q: str) -> str:
    i = text.lower().find(q.lower())
    return " ".join(text[max(0, i - 60): i + 100].split())


def search(cfg: FilesConfig, query: str, limit: int = 20) -> list[dict]:
    q = (query or "").strip()
    if not q or len(q) > 100:
        raise FileError("query must be 1-100 characters")
    limit = max(1, min(limit, 50))
    hits, scanned = [], 0
    for root in _real_roots(cfg):
        for dirpath, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name in files:
                if name.startswith("."):
                    continue
                scanned += 1
                if scanned > MAX_SCAN_FILES or len(hits) >= limit:
                    return hits
                full = Path(dirpath) / name
                if full.is_symlink():
                    continue
                st = full.stat()
                entry = {"path": str(full), "name": name, "size": st.st_size, "modified": _iso(st.st_mtime)}
                if q.lower() in name.lower():
                    hits.append({**entry, "match": "name"})
                elif _is_text(full) and st.st_size <= MAX_READ:
                    try:
                        text = full.read_text(errors="ignore")
                    except OSError:
                        continue
                    if q.lower() in text.lower():
                        hits.append({**entry, "match": "content", "snippet": _snippet(text, q)})
    return hits


def read(cfg: FilesConfig, path: str) -> dict:
    p = resolve(cfg, path)
    if not p.is_file():
        raise FileError("not a file")
    if p.suffix.lower() == ".pdf":
        return {"path": str(p), "text": _pdf_text(p)[:MAX_READ]}
    if not _is_text(p):
        raise FileError(f"only text files can be read here ({', '.join(sorted(TEXT_EXT))}, pdf)")
    if p.stat().st_size > MAX_READ * 4:
        raise FileError("file is too large to read")
    data = p.read_bytes()
    if b"\x00" in data[:4096]:
        raise FileError("file looks binary")
    return {"path": str(p), "text": data.decode("utf-8", errors="replace")[:MAX_READ], "truncated": len(data) > MAX_READ}


def _pdf_text(p: Path) -> str:
    try:
        from Quartz import PDFDocument
        from Foundation import NSURL
    except ImportError as e:
        raise FileError("PDF reading is not available on this install") from e
    doc = PDFDocument.alloc().initWithURL_(NSURL.fileURLWithPath_(str(p)))
    if doc is None:
        raise FileError("could not open the PDF")
    return str(doc.string() or "")


def _default_trasher(p: Path) -> None:
    from Foundation import NSFileManager, NSURL
    ok, _, err = NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(NSURL.fileURLWithPath_(str(p)), None, None)
    if not ok:
        raise FileError(f"could not move to Trash: {err}")


def write(cfg: FilesConfig, path: str, text: str, overwrite: bool = False, trasher=None) -> dict:
    p = resolve(cfg, path, must_exist=False)
    if not _is_text(p):
        raise FileError(f"only text files can be written here ({', '.join(sorted(TEXT_EXT))})")
    data = (text or "").encode("utf-8")
    if len(data) > MAX_WRITE:
        raise FileError("text is too large (1 MB max)")
    if p.exists():
        if not overwrite:
            raise FileError("file already exists; pass overwrite=true to replace it (the old copy goes to the Trash)")
        if not p.is_file():
            raise FileError("target is not a file")
        (trasher or _default_trasher)(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".tmp-")
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, p)
    return {"path": str(p), "bytes": len(data)}


def move(cfg: FilesConfig, src: str, dst: str) -> dict:
    s, d = resolve(cfg, src), resolve(cfg, dst, must_exist=False)
    if not s.is_file():
        raise FileError("only files can be moved")
    if d.exists():
        raise FileError("destination already exists")
    d.parent.mkdir(parents=True, exist_ok=True)
    os.rename(s, d)
    return {"from": str(s), "to": str(d)}


def delete(cfg: FilesConfig, path: str, trasher=None) -> dict:
    p = resolve(cfg, path)
    if not p.is_file() or p.is_symlink():
        raise FileError("only regular files can be deleted")
    (trasher or _default_trasher)(p)
    return {"path": str(p), "trashed": True}
