from pathlib import Path

import json

from cider_gateway.approval_request import fingerprint
from cider_gateway.ui import templates

STATIC = Path(templates.__file__).parent / "static"


def card(args=None, status="pending", **over):
    args = args or {"to": ["pat‮@example.com"], "subject": "<b>Hi</b>", "body": "<script>alert(1)</script>" + "x" * 20000,
                    "account": "me@example.com"}
    r = {"approval_id": "A1", "kind": "mail", "tool": "mail_send-email", "args": args, "expires_at": 1600, "nonce": "N"}
    c = {"id": "A1", "kind": "mail", "summary": {"to": "x", "recipients": "<i>ctx</i>"}, "status": status, "request": r,
         "fingerprint": fingerprint(r), "created_at": 1000, "expires_at": 1600, "flags": ["hidden-direction-characters"]}
    c.update(over)
    return c


def test_card_escapes_everything_and_shows_flags_and_fingerprint():
    html = templates.render_card(card(), "NONCE")
    assert "<script>alert" not in html and "&lt;script&gt;alert(1)" in html
    assert "<b>Hi</b>" not in html and "&lt;b&gt;Hi&lt;/b&gt;" in html
    assert "&lt;i&gt;ctx" in html
    assert "Hidden text-direction characters" in html
    assert fingerprint(card()["request"]) in html
    assert html.count("<script") == html.count('<script nonce="NONCE"')  # no script without the nonce
    assert "onclick" not in html


def test_slide_only_when_pending():
    assert 'id=slide' in templates.render_card(card(), "n") and "id=deny" in templates.render_card(card(), "n")
    for st in ("sent", "denied", "expired", "failed"):
        html = templates.render_card(card(status=st), "n")
        assert "id=slide" not in html and "id=deny" not in html


def test_other_kinds_render():
    r = {"handle": "+15555550100", "text": "yo"}
    c = card(args=r, kind="messages", summary={"to": "Mia (+15555550100)"})
    c["request"]["tool"] = "messages_send_raw"
    assert "Mia" in templates.render_card(c, "n")


def _item(i, kind="mail", status="sent", created=1000, **a):
    args = a or {"to": ["pat@example.com"], "subject": "Subject " + i}
    return {"id": i, "kind": kind, "summary": {}, "args": args, "status": status, "created_at": created}


def _result(items, page=1, pages=1, total=None):
    return {"items": items, "page": page, "pages": pages, "total": total if total is not None else len(items)}


def test_home_rows_pin_waiting_and_escape():
    w = [_item("w<1", status="pending", created=990, to=["<x>@e.com"], subject="<b>urgent</b>")]
    h = templates.render_home(w, _result([_item("h1")]), {}, "n", now=1000)
    assert "Waiting for you" in h and "&lt;x&gt;@e.com" in h and "&lt;b&gt;urgent" in h and "<b>urgent" not in h
    assert 'href="/a/w&lt;1"' in h and "just now" in h and "pat@example.com" in h


def test_filters_search_and_paging_links_preserve_state():
    q = {"status": "sent", "kind": "mail", "q": "dec & more"}
    h = templates.render_home([], _result([_item("a")], page=2, pages=3, total=25), q, "n", now=1000)
    assert "Page 2 of 3" in h and "Newer" in h and "Older" in h
    assert 'value="dec &amp; more"' in h and 'name=status value="sent"' in h
    assert 'class="chip on" href="/?kind=mail&amp;q=dec+%26+more">Sent' in h  # tapping the active chip clears it
    assert "status=sent&amp;kind=mail&amp;q=dec+%26+more&amp;page=3" in h
    assert "page=1" not in h  # first page has no page param


def test_empty_and_single_page():
    h = templates.render_home([], _result([], total=0), {"q": "zzz"}, "n", now=1000)
    assert "No requests match" in h and "Page " not in h and "Results" in h
    assert "1 request<" in templates.render_home([], _result([_item("a")]), {}, "n", now=1000)


def test_devices_enroll_render_and_escape():
    d = templates.render_devices([{"label": "<l>", "credential_id": "c", "added_at": 0}], "n")
    assert "&lt;l&gt;" in d and "<l>" not in d
    assert "id=code" in templates.render_enroll("n")


def test_ago():
    assert [templates.ago(1000, t) for t in (990, 880, 1000 - 7300)] == ["just now", "2 min ago", "2 h ago"]


def test_service_worker_never_caches_and_manifest_standalone():
    sw = (STATIC / "sw.js").read_text()
    assert "caches." not in sw and "fetch" not in sw.replace("// Notifications only", "")
    assert "/a/" in sw and "notificationclick" in sw
    m = json.loads((STATIC / "manifest.webmanifest").read_text())
    assert m["display"] == "standalone" and len(m["icons"]) == 2


def test_push_payload_text_matches_service_worker_fallback():
    from cider_gateway.push import BODY
    assert BODY in (STATIC / "sw.js").read_text()
