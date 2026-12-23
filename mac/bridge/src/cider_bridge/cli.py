"""cider-bridgectl: Mac-side management of approval passkeys (the trust root lives here)."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from . import approvals_log
from .approval_request import fingerprint, validate_request
from .config import approval_origin, approval_paths
from .enroll import EnrollmentSessions
from .trust import TrustStore


def _notify(text: str) -> None:
    try:
        subprocess.run(["osascript", "-e", f'display notification "{text}" with title "Cider Press"'],
                       capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass


class Deps:
    """Network and prompt seams for `approve` (real by default, faked in tests)."""

    def __init__(self, origin: str, ask=input):
        self.origin, self.ask = origin, ask

    def _token(self) -> str:
        from .config import keychain_token
        t = keychain_token()
        if not t:
            raise RuntimeError("no bridge token in the Keychain")
        return t

    def fetch_pending(self) -> list[dict]:
        import httpx
        r = httpx.get(f"{self.origin}/api/pending", headers={"authorization": f"Bearer {self._token()}"}, timeout=10)
        r.raise_for_status()
        return r.json()["pending"]

    def report(self, aid: str, status: str, error: str | None = None) -> None:
        import httpx
        try:
            httpx.post(f"{self.origin}/api/outcome/{aid}", json={"status": status, "error": error},
                       headers={"authorization": f"Bearer {self._token()}"}, timeout=10)
        except Exception:
            pass  # the Mac's audit log is the record; the Pi row just stays pending until it expires

    def bridge_send(self, request: dict) -> dict:
        import asyncio

        from fastmcp import Client
        from fastmcp.client.transports import StreamableHttpTransport

        async def go():
            url = "http://127.0.0.1:8765/mcp"
            async with Client(StreamableHttpTransport(url, headers={"Authorization": f"Bearer {self._token()}"})) as c:
                return (await c.call_tool("breakglass_send", {"request": request})).data
        return asyncio.run(go())


def _show(item: dict, fp: str, out) -> None:
    a = item["request"]["args"]
    out(f"Request {fp}  ({item['kind']}, {item['request']['tool']})")
    for k in ("to", "handle", "cc", "subject", "account"):
        if a.get(k):
            out(f"  {k}: {a[k]}")
    out("  ---")
    out(str(a.get("body") or a.get("text") or ""))
    out("  ---")


def main(argv: list[str] | None = None, *, paths: dict | None = None, env=None, out=print, notify=_notify,
         deps: "Deps | None" = None) -> int:
    paths = paths or approval_paths()
    env = os.environ if env is None else env
    ap = argparse.ArgumentParser(prog="cider-bridgectl")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("enroll").add_argument("label")
    sub.add_parser("devices")
    sub.add_parser("remove").add_argument("label")
    sub.add_parser("log").add_argument("-n", type=int, default=20)
    sub.add_parser("approve").add_argument("id", nargs="?")
    args = ap.parse_args(argv)
    trust = TrustStore(paths["trust_path"])

    if args.cmd == "enroll":
        origin = approval_origin(env)
        if not origin:
            out("CIDER_APPROVAL_ORIGIN is not set (the approval app's https origin).")
            return 2
        if any(d["label"] == args.label for d in trust.list()):
            out(f"A device named {args.label!r} is already enrolled.")
            return 1
        sessions = EnrollmentSessions(trust, Path(paths["trust_path"]).with_name("enroll.json"),
                                      origin=origin, rp_id=urlparse(origin).hostname or "")
        code = sessions.create(args.label)
        out(f"Enrolment code for {args.label!r} (valid 10 minutes, single use): {code}")
        out(f"On that device open {origin}/enroll and enter it.")
        notify(f"Enrolment started for {args.label}")
        return 0
    if args.cmd == "devices":
        for d in trust.list():
            out(f"{d['label']}\t{time.strftime('%Y-%m-%d %H:%M', time.localtime(d['added_at']))}\t{d['credential_id'][:12]}…")
        if not trust.list():
            out("No devices enrolled (sends are not gated yet).")
        return 0
    if args.cmd == "remove":
        if not trust.remove(args.label):
            out(f"No device named {args.label!r}.")
            return 1
        approvals_log.write(paths["audit_path"], {"time": time.time(), "tool": "remove_device", "label": "mac-cli",
                                                  "recipient": args.label, "outcome": "removed"})
        out(f"Removed {args.label!r}." + ("" if trust.armed() else " No devices left: sends are no longer gated."))
        notify(f"Device removed: {args.label}")
        return 0
    if args.cmd == "log":
        for e in approvals_log.tail(paths["audit_path"], args.n):
            out(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(e.get('time', 0)))} "
                f"{e.get('outcome', '?'):<22} {e.get('label', '-'):<10} {e.get('tool', '-')} "
                f"{e.get('recipient', '')} {e.get('subject', '')}".rstrip())
        return 0
    if args.cmd == "approve":
        from types import SimpleNamespace

        from .gate import arm_breakglass
        origin = approval_origin(env)
        if not origin:
            out("CIDER_APPROVAL_ORIGIN is not set (the approval app's https origin).")
            return 2
        deps = deps or Deps(origin)
        try:
            pending = deps.fetch_pending()
        except Exception as e:
            out(f"Could not reach the approval app ({type(e).__name__}). Is Tailscale up on both ends?")
            return 2
        if args.id:
            pending = [p for p in pending if p["id"] == args.id]
        if not pending:
            out("Nothing pending.")
            return 0
        if len(pending) > 1:
            for p in pending:
                out(f"{p['id']}  {fingerprint(p['request'])}  {p['kind']}  {p['summary'].get('to', '')}")
            out("Run: cider-bridgectl approve <id>")
            return 0
        item = pending[0]
        try:
            validate_request(item["request"])
        except (ValueError, KeyError):
            out("The approval app sent a malformed request. Nothing was sent.")
            return 1
        fp = fingerprint(item["request"])  # recomputed here: never trust the Pi's own copy of the code
        _show(item, fp, out)
        typed = deps.ask("Type the request code above to send it from this Mac (anything else cancels): ")
        if typed.strip().upper() != fp:
            out("Code did not match. Nothing was sent.")
            return 1
        arm_breakglass(SimpleNamespace(trust_path=paths["trust_path"]), item["request"])
        try:
            res = deps.bridge_send(item["request"])
        except Exception as e:
            deps.report(item["id"], "failed", type(e).__name__)
            out(f"Send failed or outcome unknown ({type(e).__name__}). Check before retrying.")
            return 1
        if res.get("status") != "sent":
            out(f"Not sent: {res.get('reason', 'rejected')}")
            return 1
        deps.report(item["id"], "sent")
        out("Sent (logged as break-glass).")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
