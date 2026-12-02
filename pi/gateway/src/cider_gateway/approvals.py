"""Held sends: nothing leaves until the user taps Approve on a page served from the Pi.
Claude can request a send but cannot approve it or alter what was held."""
import hashlib
import hmac
import html
import secrets
import time

from fastmcp.exceptions import ToolError

from .offline import looks_offline

TTL_S = 600
DAY_S = 86400


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Approvals:
    def __init__(self, store, call_mac, notify, public_url, clock=time.time, ttl=TTL_S, daily_limit=5):
        self.store, self.call_mac, self.notify = store, call_mac, notify
        self.public_url, self.clock, self.ttl, self.daily_limit = public_url.rstrip("/"), clock, ttl, daily_limit

    async def request(self, kind, summary, tool, args):
        now = self.clock()
        if self.store.approvals_counted(now - DAY_S, now - self.ttl, kind) >= self.daily_limit:
            raise ToolError(f"Daily send limit reached ({self.daily_limit} per 24 hours for {kind}). Try again tomorrow.")
        aid, token = secrets.token_urlsafe(9), secrets.token_urlsafe(32)
        self.store.approval_add(aid, _hash(token), kind, summary, tool, args, now)
        who = summary.get("to") or "recipient"
        self.notify("Cider Press: approve?", f"Approve sending a {kind} item to {who}? Opens in 10 min.",
                    click=f"{self.public_url}/approve/{aid}?t={token}")
        return {"id": aid, "status": "pending", "expires_in_seconds": self.ttl,
                "message": "Waiting for the user to approve on their phone. Nothing has been sent."}

    def status(self, aid):
        row = self.store.approval_get(aid)
        if not row:
            return {"status": "unknown"}
        st = row["status"]
        if st == "pending" and self.clock() - row["created_at"] > self.ttl:
            st = "expired"
        return {"id": aid, "status": st}

    def _row(self, aid, token):
        row = self.store.approval_get(aid)
        if not row:
            return None, "unknown"
        if not hmac.compare_digest(row["token_hash"], _hash(token or "")):
            return None, "rejected"
        return row, None

    def page(self, aid, token):
        row, err = self._row(aid, token)
        if err:
            raise PermissionError(err) if err == "rejected" else KeyError(aid)
        e = html.escape
        lines = "".join(f"<p><b>{e(str(k).title())}:</b></p><pre>{e(str(v))}</pre>" for k, v in row["summary"].items())
        live = row["status"] == "pending" and self.clock() - row["created_at"] <= self.ttl
        form = (f'<form method="post" action="/approve/{e(aid)}"><input type="hidden" name="t" value="{e(token)}">'
                '<button name="action" value="approve" style="font-size:1.2em;padding:.6em 1.2em">Approve and send</button> '
                '<button name="action" value="deny" style="font-size:1.2em;padding:.6em 1.2em">Deny</button></form>'
                if live else f"<p>This request is {e(row['status'] if row['status'] != 'pending' else 'expired')}.</p>")
        return ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
                f"<title>Approve send</title><body style='font-family:system-ui;max-width:34em;margin:1em auto;padding:0 1em'>"
                f"<h2>Approve this {e(row['kind'])} send?</h2>{lines}{form}</body>")

    async def decide(self, aid, token, approve):
        row, err = self._row(aid, token)
        if err:
            return {"status": err}
        if row["status"] != "pending":
            return {"status": row["status"], "replayed": True}
        now = self.clock()
        if now - row["created_at"] > self.ttl:
            self.store.approval_set(aid, "expired", now)
            return {"status": "expired"}
        if not approve:
            self.store.approval_set(aid, "denied", now)
            return {"status": "denied"}
        try:
            await self.call_mac(row["tool"], row["args"])
        except Exception as e:
            if looks_offline(e):
                return {"status": "pending", "message": "The Mac is offline. Open the link again in a minute to retry."}
            self.store.approval_set(aid, "failed", now, error=f"{type(e).__name__}: {str(e)[:200]}")
            return {"status": "failed", "message": "Outcome unknown (the send may or may not have happened). Check before retrying."}
        self.store.approval_set(aid, "sent", now)
        return {"status": "sent"}
