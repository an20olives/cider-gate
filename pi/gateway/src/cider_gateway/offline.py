"""When the Mac is unreachable: serve reads from cache, queue writes. Never guesses on ambiguous failures."""
import errno
import json
import time
from datetime import datetime, timezone

import httpx
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware
from fastmcp.tools.tool import ToolResult
from mcp.types import TextContent

WRITE_ACTIONS = {"create", "update", "delete", "toggle", "reorder"}
MAX_CACHE_BYTES = 2_000_000
CONNECT_ERRNOS = {errno.ECONNREFUSED, errno.EHOSTUNREACH, errno.ENETUNREACH, errno.ENETDOWN, errno.ETIMEDOUT}


READ_TOOLS = {"contacts_search", "notes_folders", "notes_search", "notes_read"}
WRITE_TOOLS = {"reminders_native_tags", "notes_create"}


def classify(tool: str, args: dict) -> str:
    if tool in WRITE_TOOLS:
        return "write"
    if tool in READ_TOOLS:
        return "read"
    if tool.startswith(("reminders_", "calendar_")):
        action = (args or {}).get("action")
        if action == "read":
            return "read"
        if action in WRITE_ACTIONS:
            return "write"
    return "other"


def cache_key(tool: str, args: dict) -> str:
    return tool + ":" + json.dumps(args or {}, sort_keys=True, default=str)


def is_connect_failure(exc, _depth=0) -> bool:
    """True only if the request provably never reached the Mac (safe to retry later)."""
    if exc is None or _depth > 12:
        return False
    if isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, ConnectionRefusedError)):
        return True
    if isinstance(exc, OSError) and exc.errno in CONNECT_ERRNOS:
        return True
    subs = list(getattr(exc, "exceptions", None) or [])
    subs += [e for e in (exc.__cause__, exc.__context__) if e is not None]
    return any(is_connect_failure(e, _depth + 1) for e in subs)


def looks_offline(e: BaseException) -> bool:
    """Connection-phase failure (the proxy reports these as plain text); nothing was sent to the Mac."""
    msg = str(e)
    return is_connect_failure(e) or "Client failed to connect" in msg or "All connection attempts failed" in msg


def _texts(result):
    return [c.text for c in result.content if getattr(c, "text", None) is not None]


class Offline(Middleware):
    def __init__(self, store, clock=time.time):
        self.store, self.clock = store, clock

    async def on_call_tool(self, context, call_next):
        tool, args = context.message.name, context.message.arguments or {}
        kind = classify(tool, args)
        if kind == "other":
            return await call_next(context)
        try:
            result = await call_next(context)
        except ToolError as e:
            if looks_offline(e):
                return self._offline(kind, tool, args)
            raise
        except Exception as e:
            if not looks_offline(e):
                raise ToolError(f"Mac unreachable ({type(e).__name__}); outcome unknown, not retried") from e
            return self._offline(kind, tool, args)
        if kind == "read":
            payload = {"content": _texts(result), "structured": result.structured_content}
            if len(json.dumps(payload, default=str)) <= MAX_CACHE_BYTES:
                self.store.cache_put(cache_key(tool, args), payload, self.clock())
        return result

    def _offline(self, kind, tool, args):
        if kind == "read":
            hit = self.store.cache_get(cache_key(tool, args))
            if hit is None:
                raise ToolError("Mac unreachable and no saved copy of this yet; try again when it is back online")
            payload, saved = hit
            when = datetime.fromtimestamp(saved, timezone.utc).isoformat(timespec="seconds")
            note = f"WARNING: the Mac is offline. This is the last saved copy from {when}; it may be out of date."
            return ToolResult(content=[TextContent(type="text", text=t) for t in [note, *payload["content"]]],
                              structured_content=payload["structured"])
        qid = self.store.queue_add(tool, args, self.clock())
        msg = "The Mac is offline. This change is queued and will be applied automatically when it is back online."
        return ToolResult(content=msg, structured_content={"queued": True, "id": f"queued-{qid}", "message": msg})
