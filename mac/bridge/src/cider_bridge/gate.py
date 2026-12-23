"""Refuse every send-class tool unless it arrives through a verified, signed approval."""
from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import urlparse

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware, MiddlewareContext
import mcp.types

from . import approvals_log
from .approval_request import challenge_for, validate_request
from .trust import SpentStore, TrustError, TrustStore
from .verify import ApprovalRejected, verify_approval


def _norm(name: str) -> str:
    return name.lower().replace("_", "-")


# apple-mail-mcp@2.20.67 marks exactly these tools as SEND-class (build/index.js annotations);
# create-rule / enable-rule are included because mail rules can auto-forward. Names carry the mount prefix.
RULE_TOOLS = frozenset(_norm(n) for n in ("mail_create-rule", "mail_enable-rule"))
APPROVABLE_TOOLS = frozenset(_norm(n) for n in (
    "mail_send-email", "mail_reply-to-message", "mail_forward-message",
    "mail_send-saved-draft", "mail_send-serial-email", "messages_send_raw", "shortcuts_run_gated"))
GATED_TOOLS = APPROVABLE_TOOLS | RULE_TOOLS


def is_gated(tool: str, args: dict | None) -> bool:
    n = _norm(tool)
    if n not in GATED_TOOLS:
        return False
    if n == _norm("mail_reply-to-message") and (args or {}).get("send") is False:
        return False  # saving a draft reply does not send
    return True


def _armed(trust: TrustStore) -> bool:
    try:
        return trust.armed()
    except TrustError:
        return True  # unreadable trust store: fail closed


class SendGate(Middleware):
    def __init__(self, trust: TrustStore):
        self.trust = trust

    async def on_call_tool(self, context: MiddlewareContext, call_next):
        msg = context.message
        if _armed(self.trust) and is_gated(msg.name, msg.arguments):
            raise ToolError("This tool only runs through an approved send.")
        return await call_next(context)


def _summary(tool_args: dict) -> tuple[str, str]:
    to = tool_args.get("to") or tool_args.get("handle") or tool_args.get("name") or ""
    if isinstance(to, list):
        to = ", ".join(map(str, to))
    return str(to), str(tool_args.get("subject", ""))


def make_approved_send(proxy, cfg, *, clock=time.time):
    trust = TrustStore(cfg.trust_path)
    spent = SpentStore(cfg.spent_path, clock=clock)
    rp_id = urlparse(cfg.origin).hostname or ""

    async def approved_send(request: dict, assertion: dict) -> dict:
        """INTERNAL: run a held send once a passkey signature over exactly this request verifies."""
        entry = {"time": clock(), "tool": (request or {}).get("tool") if isinstance(request, dict) else None}
        try:
            if not cfg.origin or not rp_id:
                raise ApprovalRejected("origin")
            v = verify_approval(request, assertion, trust, spent, origin=cfg.origin, rp_id=rp_id, now=clock())
            if _norm(request["tool"]) not in APPROVABLE_TOOLS:
                raise ApprovalRejected("malformed")
        except ApprovalRejected as e:
            approvals_log.write(cfg.audit_path, {**entry, "outcome": f"rejected:{e.reason}"})
            return {"status": "rejected", "reason": e.reason}
        to, subject = _summary(request["args"])
        entry.update(credential_id=v.credential_id, label=v.label, request_hash=v.request_hash,
                     recipient=to, subject=subject)
        ctx = MiddlewareContext(
            message=mcp.types.CallToolRequestParams(name=request["tool"], arguments=request["args"]),
            source="client", type="request", method="tools/call")
        try:
            # Straight to the tool manager: this is the one sanctioned path past the gate.
            result = await proxy._call_tool(ctx)
        except Exception as e:
            approvals_log.write(cfg.audit_path, {**entry, "outcome": f"error:{type(e).__name__}"})
            raise
        approvals_log.write(cfg.audit_path, {**entry, "outcome": "sent"})
        text = " ".join(getattr(c, "text", "") for c in getattr(result, "content", []) or [])
        return {"status": "sent", "result": text[:500]}

    return approved_send


BREAKGLASS_TTL_S = 120


def breakglass_path(cfg) -> Path:
    return Path(cfg.trust_path).with_name("breakglass.json")


def arm_breakglass(cfg, request: dict, clock=time.time) -> None:
    """Called only by the local CLI after the user typed the request fingerprint. The Pi cannot write this file."""
    from .trust import _read, _write
    p = breakglass_path(cfg)
    data = {k: v for k, v in _read(p, {}).items() if v > clock()}
    data[challenge_for(request).hex()] = clock() + BREAKGLASS_TTL_S
    _write(p, data)


def make_breakglass_send(proxy, cfg, *, clock=time.time):
    spent = SpentStore(cfg.spent_path, clock=clock)

    async def breakglass_send(request: dict) -> dict:
        """INTERNAL: run a held send the user confirmed at this Mac's own terminal (no passkey)."""
        from .trust import _read, _write
        entry = {"time": clock(), "label": "break-glass",
                 "tool": request.get("tool") if isinstance(request, dict) else None}
        try:
            validate_request(request)
            p = breakglass_path(cfg)
            armed = _read(p, {})
            key = challenge_for(request).hex()
            if armed.get(key, 0) <= clock():
                raise ApprovalRejected("unknown_credential")  # not confirmed locally
            if request["expires_at"] <= clock():
                raise ApprovalRejected("expired")
            if _norm(request["tool"]) not in APPROVABLE_TOOLS:
                raise ApprovalRejected("malformed")
            del armed[key]
            _write(p, armed)
            if not spent.spend("id:" + request["approval_id"], request["expires_at"]) or \
                    not spent.spend("nonce:" + request["nonce"], request["expires_at"]):
                raise ApprovalRejected("replayed")
        except (ApprovalRejected, ValueError) as e:
            reason = e.reason if isinstance(e, ApprovalRejected) else "malformed"
            approvals_log.write(cfg.audit_path, {**entry, "outcome": f"rejected:{reason}"})
            return {"status": "rejected", "reason": reason}
        to, subject = _summary(request["args"])
        entry.update(request_hash=key, recipient=to, subject=subject)
        ctx = MiddlewareContext(
            message=mcp.types.CallToolRequestParams(name=request["tool"], arguments=request["args"]),
            source="client", type="request", method="tools/call")
        try:
            await proxy._call_tool(ctx)
        except Exception as e:
            approvals_log.write(cfg.audit_path, {**entry, "outcome": f"error:{type(e).__name__}"})
            raise
        approvals_log.write(cfg.audit_path, {**entry, "outcome": "sent"})
        return {"status": "sent"}

    return breakglass_send
