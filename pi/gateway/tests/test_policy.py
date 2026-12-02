import json

from cider_gateway.audit import write
from cider_gateway.policy import decide


def test_reads_allowed():
    assert decide("reminders_tasks", {"action": "read"}).allowed
    assert decide("calendar_events", {"action": "read", "startDate": "2026-12-01"}).allowed


def test_list_delete_denied():
    d = decide("reminders_lists", {"action": "delete", "name": "Inbox"})
    assert not d.allowed and "list" in d.reason.lower()


def test_single_reminder_delete_allowed():
    assert decide("reminders_tasks", {"action": "delete", "id": "ABC"}).allowed


def test_bulk_delete_denied():
    assert not decide("reminders_tasks", {"action": "delete", "ids": ["a", "b"]}).allowed
    assert not decide("calendar_events", {"action": "delete", "ids": ["a", "b", "c"]}).allowed


def test_delete_without_target_denied():
    assert not decide("reminders_tasks", {"action": "delete"}).allowed


def test_unknown_tool_allowed_through_but_not_delete_named():
    assert decide("reminders_subtasks", {"action": "create", "id": "x"}).allowed


def test_audit_has_no_record_contents(tmp_path):
    p = tmp_path / "audit.jsonl"
    write(p, "reminders_tasks", "create", "ok")
    line = json.loads(p.read_text().splitlines()[0])
    assert set(line) == {"time", "tool", "action", "outcome"}
    assert line["tool"] == "reminders_tasks" and line["outcome"] == "ok"


import pytest as _pytest


def test_unlisted_tools_are_denied_by_default():
    for tool in ("mail_send_email", "mail_delete_message", "mail_create_rule", "mail_forward_message", "run_shell", "mail_set_account_settings"):
        assert not decide(tool, {}).allowed


def test_mail_reads_and_drafts_allowed():
    for tool in ("mail_search_messages", "mail_get_message", "mail_list_messages", "mail_create_draft", "mail_mark_as_read"):
        assert decide(tool, {}).allowed


def test_reply_allowed_only_as_draft():
    assert not decide("mail_reply_to_message", {"id": "1", "body": "x"}).allowed  # send defaults to true
    assert not decide("mail_reply_to_message", {"id": "1", "body": "x", "send": True}).allowed
    assert decide("mail_reply_to_message", {"id": "1", "body": "x", "send": False}).allowed


def test_attachments_never_allowed_on_mail_calls():
    assert not decide("mail_create_draft", {"to": ["a@example.com"], "subject": "s", "body": "b", "attachments": ["/etc/passwd"]}).allowed
