"""Read-only Messages history (chat.db opened with mode=ro). Sending lives elsewhere, behind phone approval."""
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB = str(Path.home() / "Library" / "Messages" / "chat.db")
APPLE_EPOCH = 978307200
MAX_QUERY, MAX_TEXT = 100, 2000


def open_ro(path=None):
    db = sqlite3.connect(f"file:{path or DEFAULT_DB}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def decode_attributed_body(blob):
    """Newer macOS keeps the text in an NSAttributedString typedstream when message.text is NULL."""
    if not blob:
        return None
    try:
        i = blob.index(b"NSString") + len(b"NSString")
        seg = blob[i:]
        seg = seg[seg.index(b"+") + 1:]
        n, start = seg[0], 1
        if n == 0x81:
            n, start = int.from_bytes(seg[1:3], "little"), 3
        elif n == 0x82:
            n, start = int.from_bytes(seg[1:5], "little"), 5
        text = seg[start:start + n].decode("utf-8", errors="replace")
        return text or None
    except (ValueError, IndexError):
        return None


def _text(row):
    return row["text"] or decode_attributed_body(row["attributedBody"]) or ""


def _iso(ns):
    secs = ns / 1e9 if ns > 1e12 else ns
    return datetime.fromtimestamp(secs + APPLE_EPOCH, timezone.utc).isoformat(timespec="seconds")


def _ns(unix_ts):
    return int((unix_ts - APPLE_EPOCH) * 1e9)


def _norm(h):
    h = (h or "").strip().lower()
    return h if "@" in h else re.sub(r"\D", "", h)[-10:]


def _check_text(q):
    q = (q or "").strip()
    if not q or len(q) > MAX_QUERY:
        raise ValueError(f"query must be 1-{MAX_QUERY} characters")
    return q


def resolve_participant(participant, search):
    p = (participant or "").strip()
    if not p or len(p) > MAX_QUERY:
        raise ValueError("participant required")
    if "@" in p or len(re.sub(r"\D", "", p)) >= 7:
        return [p]
    found = search(p, limit=3)
    ids = [x for c in found for x in (c.get("phones", []) + c.get("emails", []))]
    if not ids:
        raise ValueError(f"no contact with a phone or email matches '{p}'")
    return ids


def read_conversation(identifiers, days=14, limit=50, db_path=None, now=None):
    want = {_norm(i) for i in identifiers or [] if i}
    if not want:
        raise ValueError("at least one phone number or email required")
    now = now or time.time()
    cutoff = _ns(now - max(1, min(days, 365)) * 86400)
    db = open_ro(db_path)
    try:
        ids = [r["ROWID"] for r in db.execute("SELECT ROWID, id FROM handle") if _norm(r["id"]) in want]
        if not ids:
            return []
        q = ",".join("?" * len(ids))
        rows = db.execute(f"""SELECT DISTINCT m.ROWID, m.text, m.attributedBody, m.date, m.is_from_me FROM message m
            JOIN chat_message_join c ON c.message_id = m.ROWID JOIN chat_handle_join j ON j.chat_id = c.chat_id
            WHERE j.handle_id IN ({q}) AND m.date >= ? ORDER BY m.date DESC, m.ROWID DESC LIMIT ?""",
                          (*ids, cutoff, max(1, min(limit, 200)))).fetchall()
    finally:
        db.close()
    return [{"time": _iso(r["date"]), "from": "me" if r["is_from_me"] else "them", "text": _text(r)[:MAX_TEXT]}
            for r in reversed(rows)]


def search_messages(query, limit=10, db_path=None, now=None, scan=3000):
    q = _check_text(query).casefold()
    db = open_ro(db_path)
    try:
        rows = db.execute("""SELECT m.ROWID, m.text, m.attributedBody, m.date, m.is_from_me,
            (SELECT h.id FROM chat_message_join c JOIN chat_handle_join j ON j.chat_id = c.chat_id
             JOIN handle h ON h.ROWID = j.handle_id WHERE c.message_id = m.ROWID LIMIT 1) AS peer
            FROM message m ORDER BY m.date DESC LIMIT ?""", (scan,)).fetchall()
    finally:
        db.close()
    out = []
    for r in rows:
        t = _text(r)
        if q in t.casefold():
            out.append({"time": _iso(r["date"]), "from": "me" if r["is_from_me"] else "them", "with": r["peer"], "text": t[:300]})
            if len(out) >= max(1, min(limit, 25)):
                break
    return out


def list_chats(limit=20, db_path=None, now=None):
    db = open_ro(db_path)
    try:
        rows = db.execute("""SELECT ch.chat_identifier AS ident, ch.display_name AS name, MAX(m.date) AS last
            FROM chat ch JOIN chat_message_join c ON c.chat_id = ch.ROWID JOIN message m ON m.ROWID = c.message_id
            GROUP BY ch.ROWID ORDER BY last DESC LIMIT ?""", (max(1, min(limit, 50)),)).fetchall()
    finally:
        db.close()
    return [{"with": r["ident"], "name": r["name"], "last_message_at": _iso(r["last"])} for r in rows]
