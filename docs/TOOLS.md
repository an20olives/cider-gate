# Tool reference

Names use letters, digits and underscores only (some clients reject hyphens).

| Tool | Kind | Notes |
|---|---|---|
| `reminders_tasks`, `reminders_lists`, `reminders_subtasks` | read/write | one delete at a time; list deletes refused |
| `reminders_native_tags` | write | sets native Apple tags (needs the Shortcut); also mirrored automatically after tag writes |
| `reminders_system_guide` | read | your rules, served to every client |
| `calendar_events`, `calendar_calendars` | read/write | |
| `contacts_search` | read | read-only by construction |
| `notes_folders`, `notes_search`, `notes_read` | read | content labeled untrusted |
| `notes_create` | write | create only |
| `mail_list_accounts`, `mail_list_mailboxes`, `mail_list_messages`, `mail_search_messages`, `mail_get_message`, `mail_get_thread`, ... | read | content labeled untrusted |
| `mail_mark_as_read`, `mail_flag_message`, ... | write | |
| `mail_create_draft`, `mail_reply_to_message` (send=false only) | write | drafts only; no attachments |
| `mail_send`, `mail_reply` | **held** | pending until approved on the phone; signature appended automatically |
| `messages_chats`, `messages_search`, `messages_read` | read | content labeled untrusted |
| `messages_send` | **held** | saved contacts only (by name, optional number label) |
| `cider_approval_status`, `cider_queue_status` | read | status of held sends and the offline queue |

Offline behavior: reads of Reminders/Calendar/Contacts/Notes fall back to a saved copy flagged as possibly stale; writes
are queued and replayed in order when the Mac returns. Mail and Messages content is never cached on the gateway.
