"""Held sends. Nothing leaves until a passkey on an enrolled device signs the exact request and the Mac
verifies that signature. The Pi can relay and display, but cannot approve or alter what was held."""
import asyncio
import base64
import time

from fastmcp.exceptions import ToolError

from .approval_request import build_request, challenge_for, fingerprint
from .offline import looks_offline

TTL_S = 600
DAY_S = 86400


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class Approvals:
    def __init__(self, store, call_mac, notify, push=None, clock=time.time, ttl=TTL_S, daily_limit=5):
        self.store, self.call_mac, self.notify, self.push = store, call_mac, notify, push
        self.clock, self.ttl, self.daily_limit = clock, ttl, daily_limit
        self._locks: dict[str, asyncio.Lock] = {}

    async def request(self, kind, summary, tool, args):
        now = self.clock()
        if self.store.approvals_counted(now - DAY_S, now - self.ttl, kind) >= self.daily_limit:
            raise ToolError(f"Daily send limit reached ({self.daily_limit} per 24 hours for {kind}). Try again tomorrow.")
        import secrets
        aid = secrets.token_urlsafe(16)
        r = build_request(aid, kind, tool, args, now, self.ttl)
        self.store.approval_add_v2(aid, r["nonce"], kind, summary, tool, args, now, r["expires_at"])
        self.notify("Cider Press", f"Approval pending ({kind})")
        if self.push:
            try:
                await self.push.notify_all(aid)
            except Exception:
                pass  # a push failure must never lose or block the request
        return {"id": aid, "status": "pending", "expires_in_seconds": self.ttl,
                "message": "Waiting for the user to approve on their phone. Nothing has been sent."}

    def _request_of(self, row):
        return {"approval_id": row["id"], "kind": row["kind"], "tool": row["tool"], "args": row["args"],
                "expires_at": row["expires_at"], "nonce": row["nonce"]}

    def _effective(self, row):
        st = row["status"]
        if st == "pending" and self.clock() >= (row["expires_at"] or 0):
            return "expired"
        return st

    def status(self, aid):
        row = self.store.approval_get(aid)
        return {"status": "unknown"} if not row else {"id": aid, "status": self._effective(row)}

    def card(self, aid):
        row = self.store.approval_get(aid)
        if not row or row["nonce"] is None:
            return None
        r = self._request_of(row)
        return {"id": aid, "kind": row["kind"], "summary": row["summary"], "status": self._effective(row),
                "request": r, "challenge": _b64(challenge_for(r)), "fingerprint": fingerprint(r),
                "created_at": row["created_at"], "expires_at": row["expires_at"], "error": row["error"]}

    def history(self, limit=30):
        return [{"id": r["id"], "kind": r["kind"], "summary": r["summary"], "status": self._effective(r),
                 "created_at": r["created_at"]} for r in self.store.approvals_recent(limit)]

    def browse(self, status=None, kind=None, q="", page=1, per_page=10):
        """One page of requests. With no filter at all the list excludes waiting items (the home screen pins those)."""
        now = self.clock()
        rows, total = self.store.approvals_search(status or (None if (kind or q) else "history"), kind, (q or "").strip()[:100],
                                                  per_page, (max(1, page) - 1) * per_page, now)
        pages = max(1, -(-total // per_page))
        if page > pages:
            return self.browse(status, kind, q, pages, per_page)
        items = [{"id": r["id"], "kind": r["kind"], "summary": r["summary"], "args": r["args"],
                  "status": self._effective(r), "created_at": r["created_at"]} for r in rows]
        return {"items": items, "page": page, "pages": pages, "total": total}

    def pending(self):
        return [{"id": r["id"], "kind": r["kind"], "summary": r["summary"], "args": r["args"], "status": "pending",
                 "created_at": r["created_at"], "request": self._request_of(r),
                 "fingerprint": fingerprint(self._request_of(r))} for r in self.store.approvals_pending(self.clock())]

    def deny(self, aid):
        row = self.store.approval_get(aid)
        if not row:
            return {"status": "unknown"}
        if row["status"] != "pending":
            return {"status": self._effective(row), "replayed": True}
        self.store.approval_set(aid, "denied", self.clock())
        return {"status": "denied"}

    def record_outcome(self, aid, status, error=None):
        row = self.store.approval_get(aid)
        if not row or status not in ("sent", "failed"):
            return {"status": "unknown"}
        if row["status"] != "pending":
            return {"status": row["status"], "replayed": True}
        self.store.approval_set(aid, status, self.clock(), error=error)
        return {"status": status}

    async def decide_signed(self, aid, assertion):
        async with self._locks.setdefault(aid, asyncio.Lock()):
            row = self.store.approval_get(aid)
            if not row or row["nonce"] is None:
                return {"status": "unknown"}
            if row["status"] != "pending":
                return {"status": row["status"], "replayed": True}
            now = self.clock()
            if now >= row["expires_at"]:
                self.store.approval_set(aid, "expired", now)
                return {"status": "expired"}
            try:
                out = await self.call_mac("approved_send", {"request": self._request_of(row), "assertion": assertion})
            except Exception as e:
                if looks_offline(e):
                    return {"status": "pending", "message": "The Mac is offline. Try again in a minute."}
                self.store.approval_set(aid, "failed", now, error=f"{type(e).__name__}: {str(e)[:200]}")
                return {"status": "failed", "message": "Outcome unknown (the send may or may not have happened). Check before retrying."}
            if out.get("status") == "sent":
                self.store.approval_set(aid, "sent", now)
                return {"status": "sent"}
            return {"status": "pending", "rejected": out.get("reason", "rejected"),
                    "message": "The Mac did not accept that approval. Try again."}
