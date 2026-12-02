import sqlite3

import pytest

from cider_bridge import messages

APPLE_EPOCH = 978307200


def attributed(text: str) -> bytes:
    """A realistic typedstream blob as macOS stores it when `text` is NULL."""
    t = text.encode()
    ln = bytes([len(t)]) if len(t) < 0x80 else b"\x81" + len(t).to_bytes(2, "little")
    return (b"\x04\x0bstreamtyped\x81\xe8\x03\x84\x01@\x84\x84\x84\x12NSAttributedString\x00\x84\x84\x08NSObject\x00\x85\x92"
            b"\x84\x84\x84\x08NSString\x01\x94\x84\x01+" + ln + t + b"\x86\x84\x02iI\x01\x0b\x92\x84\x84\x84\x0cNSDictionary")


def make_db(path):
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE handle (ROWID INTEGER PRIMARY KEY, id TEXT, service TEXT);
        CREATE TABLE message (ROWID INTEGER PRIMARY KEY, guid TEXT, text TEXT, attributedBody BLOB, handle_id INTEGER,
                              date INTEGER, is_from_me INTEGER, service TEXT);
        CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, chat_identifier TEXT, display_name TEXT);
        CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER);
        CREATE TABLE chat_handle_join (chat_id INTEGER, handle_id INTEGER);
    """)
    db.execute("INSERT INTO handle VALUES (1, '+15550100000', 'iMessage'), (2, 'steve@example.com', 'iMessage')")
    db.execute("INSERT INTO chat VALUES (1, '+15550100000', NULL), (2, 'steve@example.com', NULL)")
    db.execute("INSERT INTO chat_handle_join VALUES (1,1),(2,2)")
    def ns(days_ago): return int((1_800_000_000 - APPLE_EPOCH - days_ago * 86400) * 1e9)
    rows = [(1, "g1", "Running 10 min late", None, 1, ns(1), 0), (2, "g2", None, attributed("Sounds good, see you then"), 0, ns(1), 1),
            (3, "g3", None, attributed("é" * 70), 1, ns(2), 0), (4, "g4", "Deck is ready", None, 2, ns(30), 0)]
    db.executemany("INSERT INTO message (ROWID,guid,text,attributedBody,handle_id,date,is_from_me) VALUES (?,?,?,?,?,?,?)", rows)
    db.executemany("INSERT INTO chat_message_join VALUES (?,?)", [(1, 1), (1, 2), (1, 3), (2, 4)])
    db.commit()
    db.close()


@pytest.fixture
def dbp(tmp_path):
    p = tmp_path / "chat.db"
    make_db(p)
    return str(p)


NOW = 1_800_000_000


def test_decode_attributed_body_short_and_long():
    assert messages.decode_attributed_body(attributed("Hello")) == "Hello"
    long = "x" * 300
    assert messages.decode_attributed_body(attributed(long)) == long
    assert messages.decode_attributed_body(None) is None
    assert messages.decode_attributed_body(b"garbage") is None


def test_read_conversation_by_number_decodes_both_text_forms(dbp):
    out = messages.read_conversation(["+1 (555) 010-0000"], days=7, limit=50, db_path=dbp, now=NOW)
    assert [(m["from"], m["text"][:12]) for m in out] == [("them", "é" * 12), ("them", "Running 10 m"), ("me", "Sounds good,")]
    assert out[0]["text"] == "é" * 70


def test_days_window_excludes_old_messages(dbp):
    assert messages.read_conversation(["steve@example.com"], days=7, db_path=dbp, now=NOW) == []
    assert len(messages.read_conversation(["steve@example.com"], days=60, db_path=dbp, now=NOW)) == 1


def test_search_finds_text_only_present_in_attributed_body(dbp):
    hits = messages.search_messages("see you then", db_path=dbp, now=NOW)
    assert len(hits) == 1 and hits[0]["with"] == "+15550100000"


def test_chats_lists_recent_conversations(dbp):
    chats = messages.list_chats(limit=5, db_path=dbp, now=NOW)
    assert chats[0]["with"] == "+15550100000" and chats[0]["last_message_at"]


def test_database_is_opened_read_only(dbp):
    db = messages.open_ro(dbp)
    with pytest.raises(sqlite3.OperationalError):
        db.execute("INSERT INTO handle VALUES (9, 'x', 'y')")


def test_input_validation(dbp):
    for bad in ("", " ", "x" * 200):
        with pytest.raises(ValueError):
            messages.search_messages(bad, db_path=dbp, now=NOW)
    with pytest.raises(ValueError):
        messages.read_conversation([], db_path=dbp, now=NOW)


def test_module_exposes_no_write_or_send_functions():
    assert not any(n in dir(messages) for n in ("send", "send_message", "delete", "write", "update"))


def test_resolve_participant_uses_contacts_for_names_and_passes_raw_handles():
    fake = lambda q, limit=3: [{"name": "Mia Lopez", "phones": ["+1 555 010 0000"], "emails": ["mia@example.com"]}] if "mia" in q.lower() else []
    assert messages.resolve_participant("Mia", search=fake) == ["+1 555 010 0000", "mia@example.com"]
    assert messages.resolve_participant("+1 555 010 0000", search=fake) == ["+1 555 010 0000"]
    assert messages.resolve_participant("steve@example.com", search=fake) == ["steve@example.com"]
    with pytest.raises(ValueError):
        messages.resolve_participant("Nobody", search=fake)
