"""Which tool calls may reach the Mac. Deletes: single item only; deleting lists is never allowed."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str = ""


def safe_name(name: str) -> str:
    """Tool names clients see: letters, digits and underscores only (Duet rejects hyphens)."""
    return re.sub(r"[^A-Za-z0-9_]", "_", name)


_RAW_ALLOWED = {
    "calendar_calendars", "calendar_events", "reminders_lists", "reminders_subtasks", "reminders_tasks",
    "reminders_native_tags", "reminders_system_guide", "cider_queue_status", "cider_approval_status",
    "contacts_search", "notes_folders", "notes_search", "notes_read", "notes_create",
    "notes_append", "notes_update", "notes_delete",  # destructive ones are marked so the user can set "Ask"
    "files_search", "files_read", "files_write", "files_move", "files_delete",
    "focus_status", "hue_list", "hue_set", "hue_scene",
    "music_status", "music_search", "music_playlists", "music_play", "music_control", "music_volume", "shortcuts_list", "shortcuts_run",  # shortcuts_run is gateway-owned: open runs now, gated is held for passkey
    "messages_chats", "messages_search", "messages_read", "messages_send",
    "mail_send", "mail_reply",  # gateway-owned: hold the send for phone approval
    "mail_list-accounts", "mail_list-mailboxes", "mail_list-messages", "mail_search-messages", "mail_get-message",
    "mail_get-thread", "mail_get-unread-count", "mail_list-attachments", "mail_get-message-headers",
    "mail_get-mail-stats", "mail_mark-as-read", "mail_mark-as-unread", "mail_flag-message", "mail_unflag-message",
    "mail_create-draft", "mail_reply-to-message",  # reply only as a draft (see decide)
}


ALLOWED = {safe_name(n) for n in _RAW_ALLOWED}


def tool_allowed(name: str) -> bool:
    return name in ALLOWED


def decide(tool: str, args: dict) -> Decision:
    args = args or {}
    if not tool_allowed(tool):
        return Decision(False, "This tool is not available through this connector.")
    if tool.startswith("mail_") and args.get("attachments"):
        return Decision(False, "Attachments are not allowed through this connector.")
    if tool == "mail_reply_to_message" and args.get("send") is not False:
        return Decision(False, "Replies can only be saved as drafts here (send=false). Use mail_reply to request a send.")
    if args.get("action") != "delete":
        return Decision(True)
    if tool == "reminders_lists":
        return Decision(False, "Deleting a whole reminders list is not allowed through this connector.")
    ids = args.get("ids")
    if isinstance(ids, list) and len(ids) > 1:
        return Decision(False, "Bulk deletes are not allowed through this connector; delete one item at a time.")
    if not (args.get("id") or (isinstance(ids, list) and len(ids) == 1)):
        return Decision(False, "Delete needs exactly one target id.")
    return Decision(True)
