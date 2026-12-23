"""Fake Mac bridge: bearer-protected HTTP MCP server with a few Apple-like tools."""
import hmac
import sys

import uvicorn
from fastmcp import FastMCP

mcp = FastMCP("fake-mac")
SENT = []  # records every executed mail send


@mcp.tool
def reminders_lists(action: str, name: str | None = None) -> str:
    return f"lists:{action}:{name}"


@mcp.tool
def reminders_tasks(action: str, id: str | None = None, ids: list[str] | None = None) -> str:
    return f"tasks:{action}:{id}:{ids}"


@mcp.tool
def contacts_search(query: str, limit: int = 20) -> list[dict]:
    return [{"name": "Mia Lopez", "organization": "", "phones": ["+1 555 010 0000", "+1 555 010 9999"], "labeled_phones": [{"label": "Mobile", "number": "+1 555 010 0000"}, {"label": "Business", "number": "+1 555 010 9999"}], "emails": ["mia@example.com"]}] if "mia" in query.lower() else ([{"name": "Dana A", "phones": ["1"], "emails": []}, {"name": "Dana B", "phones": ["2"], "emails": []}] if "dana" in query.lower() else [])


@mcp.tool
def messages_send_raw(handle: str, text: str) -> dict:
    SENT.append({"tool": "imessage", "handle": handle, "text": text})
    return {"sent_to": handle}


@mcp.tool(name="mail_get-message")
def mail_get_message(id: str, account: str | None = None, mailbox: str | None = None) -> str:
    return "Subject: Quarterly numbers\nFrom: steve@example.com\n\nPlease send the deck."


@mcp.tool(name="mail_send-email")
def mail_send_email(to: list[str], subject: str, body: str, cc: list[str] = [], transport: str = "applescript", account: str = "") -> str:  # strict like the real server: null is rejected
    SENT.append({"tool": "send-email", "to": to, "subject": subject, "body": body, "cc": cc, "account": account})
    return "sent"


@mcp.tool(name="mail_reply-to-message")
def mail_reply(id: str, body: str, send: bool = True, replyAll: bool = False, transport: str | None = None,
               account: str | None = None, mailbox: str | None = None) -> str:
    SENT.append({"tool": "reply", "id": id, "body": body, "send": send, "replyAll": replyAll})
    return "ok"


SHORTCUTS_RUN = []


@mcp.tool
def shortcuts_list() -> list[dict]:
    return [{"name": "Home Off", "class": "open", "note": "Turns off home accessories"},
            {"name": "Reset Weekly Sprint", "class": "gated", "note": "Removes reminders"}]


@mcp.tool
def shortcuts_run_open(name: str, input: str | None = None) -> dict:
    SHORTCUTS_RUN.append(("open", name, input))
    return {"name": name, "output": "ok"}


@mcp.tool
def notes_append(id: str, text: str) -> dict:
    return {"id": id}


@mcp.tool
def files_delete(path: str) -> dict:
    return {"path": path, "trashed": True}


@mcp.tool
def hue_list() -> dict:
    return {"lights": [{"id": "L1", "name": "Desk Lamp", "on": True}], "rooms": [], "scenes": []}


@mcp.tool
def hue_set(id: str, on: bool | None = None) -> dict:
    return {"ok": True}


APPROVED = []  # approved_send calls the Mac received (request + assertion)


@mcp.tool
def approved_send(request: dict, assertion: dict) -> dict:
    APPROVED.append({"request": request, "assertion": assertion})
    if request["tool"] == "shortcuts_run_gated":
        SHORTCUTS_RUN.append(("gated", request["args"]["name"], request["args"].get("input")))
        return {"status": "sent", "result": "ok"}
    run = {"mail_send-email": mail_send_email, "mail_reply-to-message": mail_reply, "messages_send_raw": messages_send_raw}
    run[request["tool"]].fn(**request["args"])
    return {"status": "sent", "result": "ok"}


def app(token):
    inner = mcp.http_app(path="/mcp")

    async def guarded(scope, receive, send):
        if scope["type"] == "http":
            h = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(h, f"Bearer {token}".encode()):
                await send({"type": "http.response.start", "status": 401, "headers": []})
                await send({"type": "http.response.body", "body": b""})
                return
        await inner(scope, receive, send)

    return guarded
