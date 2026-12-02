"""After Claude creates/updates a reminder's tags, mirror them as NATIVE Apple tags."""
import asyncio
import logging
import re
import sys

from fastmcp.server.middleware import Middleware

from . import native

log = logging.getLogger("cider_bridge.autotag")
TAG_TEXT = re.compile(r"\[#([^\]\n]+)\]")


def tags_from_notes(notes) -> list[str]:
    return TAG_TEXT.findall(notes or "")


def needs_native_sync(tool: str, args: dict) -> bool:
    if tool != "reminders_tasks":
        return False
    args = args or {}
    return args.get("action") in ("create", "update") and any(args.get(k) for k in ("tags", "addTags", "removeTags"))


class AutoNativeTags(Middleware):
    async def on_call_tool(self, context, call_next):
        result = await call_next(context)
        msg = context.message
        if not needs_native_sync(msg.name, msg.arguments or {}):
            return result
        try:
            records = (result.structured_content or {}).get("records") or []
            rec = records[0] if records else {}
            tags = tags_from_notes(rec.get("notes"))
            if rec.get("id"):  # native tags are replaced wholesale; [] clears them
                await asyncio.to_thread(native.set_native_tags, rec["id"], tags)
        except Exception as e:  # never fail the user's write because the mirror failed
            print(f"autotag: native tag sync failed: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        return result
