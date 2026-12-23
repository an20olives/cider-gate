"""SQLite state: read cache, write queue (with id mapping). One file, survives restarts."""
import json
import sqlite3
import threading


class Store:
    def __init__(self, path):
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript("""
                CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, payload TEXT NOT NULL, saved_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS queue (id INTEGER PRIMARY KEY AUTOINCREMENT, tool TEXT NOT NULL,
                    args TEXT NOT NULL, created_at REAL NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
                    error TEXT, result TEXT);
                CREATE TABLE IF NOT EXISTS approvals (id TEXT PRIMARY KEY, token_hash TEXT NOT NULL, kind TEXT NOT NULL,
                    summary TEXT NOT NULL, tool TEXT NOT NULL, args TEXT NOT NULL, created_at REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending', decided_at REAL, error TEXT);
                CREATE TABLE IF NOT EXISTS idmap (temp_id TEXT PRIMARY KEY, real_id TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS devices (label TEXT PRIMARY KEY, credential_id TEXT NOT NULL, added_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS push (endpoint TEXT PRIMARY KEY, label TEXT NOT NULL, subscription TEXT NOT NULL);
            """)
            cols = {r[1] for r in self._db.execute("PRAGMA table_info(approvals)")}
            for col, typ in (("nonce", "TEXT"), ("expires_at", "REAL")):
                if col not in cols:
                    self._db.execute(f"ALTER TABLE approvals ADD COLUMN {col} {typ}")

    def _q(self, sql, params=()):
        with self._lock:
            return self._db.execute(sql, params).fetchall()

    def cache_put(self, key, payload, now):
        self._q("INSERT OR REPLACE INTO cache VALUES (?,?,?)", (key, json.dumps(payload), now))

    def cache_get(self, key):
        r = self._q("SELECT payload, saved_at FROM cache WHERE key=?", (key,))
        return (json.loads(r[0][0]), r[0][1]) if r else None

    def queue_add(self, tool, args, now):
        with self._lock:
            cur = self._db.execute("INSERT INTO queue (tool,args,created_at) VALUES (?,?,?)",
                                   (tool, json.dumps(args), now))
            return cur.lastrowid

    def queue_pending(self):
        return [{"id": i, "tool": t, "args": json.loads(a), "created_at": c}
                for i, t, a, c in self._q("SELECT id,tool,args,created_at FROM queue WHERE status='pending' ORDER BY id")]

    def queue_status(self, qid):
        r = self._q("SELECT status FROM queue WHERE id=?", (qid,))
        return r[0][0] if r else None

    def queue_mark(self, qid, status, error=None, result=None):
        self._q("UPDATE queue SET status=?, error=?, result=? WHERE id=?",
                (status, error, json.dumps(result) if result is not None else None, qid))

    def queue_failed(self, limit=10):
        return [{"id": i, "tool": t, "action": json.loads(a).get("action"), "error": e}
                for i, t, a, e in self._q(
                    "SELECT id,tool,args,error FROM queue WHERE status='failed' ORDER BY id DESC LIMIT ?", (limit,))]

    def stats(self):
        out = {"pending": 0, "done": 0, "failed": 0}
        for status, n in self._q("SELECT status, COUNT(*) FROM queue GROUP BY status"):
            out[status] = n
        return out

    def idmap_put(self, temp_id, real_id):
        self._q("INSERT OR REPLACE INTO idmap VALUES (?,?)", (temp_id, real_id))

    def idmap_get(self, temp_id):
        r = self._q("SELECT real_id FROM idmap WHERE temp_id=?", (temp_id,))
        return r[0][0] if r else None

    # --- approvals (held sends) ---
    def approval_add(self, aid, token_hash, kind, summary, tool, args, now):
        self._q("INSERT INTO approvals (id,token_hash,kind,summary,tool,args,created_at) VALUES (?,?,?,?,?,?,?)",
                (aid, token_hash, kind, json.dumps(summary), tool, json.dumps(args), now))

    def approval_get(self, aid):
        r = self._q("SELECT id,token_hash,kind,summary,tool,args,created_at,status,error,nonce,expires_at FROM approvals WHERE id=?", (aid,))
        return self._approval(r[0]) if r else None

    @staticmethod
    def _approval(row):
        i, th, k, sm, t, a, c, st, e, n, x = row
        return {"id": i, "token_hash": th, "kind": k, "summary": json.loads(sm), "tool": t, "args": json.loads(a),
                "created_at": c, "status": st, "error": e, "nonce": n, "expires_at": x}

    def approval_add_v2(self, aid, nonce, kind, summary, tool, args, now, expires_at):
        self._q("INSERT INTO approvals (id,token_hash,kind,summary,tool,args,created_at,nonce,expires_at) VALUES (?,'',?,?,?,?,?,?,?)",
                (aid, kind, json.dumps(summary), tool, json.dumps(args), now, nonce, expires_at))

    def approvals_recent(self, limit):
        rows = self._q("SELECT id,token_hash,kind,summary,tool,args,created_at,status,error,nonce,expires_at FROM approvals ORDER BY created_at DESC LIMIT ?", (limit,))
        return [self._approval(r) for r in rows]

    @staticmethod
    def _approval_filter(status, kind, q, now):
        where, params = [], []
        waiting = "(status='pending' AND expires_at>?)"
        if status == "waiting":
            where.append(waiting); params.append(now)
        elif status == "expired":
            where.append("((status='pending' AND expires_at<=?) OR status='expired')"); params.append(now)
        elif status in ("sent", "denied", "failed"):
            where.append("status=?"); params.append(status)
        elif status == "history":  # everything that is no longer waiting
            where.append("NOT " + waiting); params.append(now)
        if kind in ("mail", "messages", "shortcut"):
            where.append("kind=?"); params.append(kind)
        if q:
            like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            where.append("(summary LIKE ? ESCAPE '\\' OR args LIKE ? ESCAPE '\\')"); params += [like, like]
        return (" WHERE " + " AND ".join(where)) if where else "", params

    def approvals_search(self, status, kind, q, limit, offset, now):
        w, params = self._approval_filter(status, kind, q, now)
        total = self._q("SELECT COUNT(*) FROM approvals" + w, params)[0][0]
        rows = self._q("SELECT id,token_hash,kind,summary,tool,args,created_at,status,error,nonce,expires_at FROM approvals"
                       + w + " ORDER BY created_at DESC LIMIT ? OFFSET ?", params + [limit, offset])
        return [self._approval(r) for r in rows], total

    def approvals_pending(self, now):
        rows = self._q("SELECT id,token_hash,kind,summary,tool,args,created_at,status,error,nonce,expires_at FROM approvals WHERE status='pending' AND expires_at>? ORDER BY created_at", (now,))
        return [self._approval(r) for r in rows]

    # --- enrolled devices and push subscriptions ---
    def device_add(self, label, credential_id, now):
        self._q("INSERT OR REPLACE INTO devices VALUES (?,?,?)", (label, credential_id, now))

    def device_list(self):
        return [{"label": l, "credential_id": c, "added_at": a} for l, c, a in self._q("SELECT label,credential_id,added_at FROM devices ORDER BY added_at")]

    def device_remove(self, label):
        self._q("DELETE FROM devices WHERE label=?", (label,))
        self._q("DELETE FROM push WHERE label=?", (label,))

    def push_put(self, label, subscription):
        self._q("INSERT OR REPLACE INTO push VALUES (?,?,?)", (subscription["endpoint"], label, json.dumps(subscription)))

    def push_list(self):
        return [{"label": l, "subscription": json.loads(s)} for l, s in self._q("SELECT label,subscription FROM push")]

    def push_drop(self, endpoint):
        self._q("DELETE FROM push WHERE endpoint=?", (endpoint,))

    def approval_set(self, aid, status, now, error=None):
        self._q("UPDATE approvals SET status=?, decided_at=?, error=? WHERE id=?", (status, now, error, aid))

    def approvals_counted(self, since, pending_since, kind):
        r = self._q("SELECT COUNT(*) FROM approvals WHERE kind=? AND ((status='sent' AND decided_at>=?) OR (status='pending' AND created_at>=?))",
                    (kind, since, pending_since))
        return r[0][0]
