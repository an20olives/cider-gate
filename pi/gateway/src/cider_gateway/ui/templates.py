"""HTML for the approval app. Every dynamic value goes through html.escape; scripts are external files."""
import html
import time

e = html.escape


def _page(title, body, nonce, scripts=()):
    tags = "".join(f'<script nonce="{e(nonce)}" src="/static/{s}" defer></script>' for s in ("common.js", *scripts))
    return ("<!doctype html><html lang=en><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1,viewport-fit=cover'>"
            "<meta name=apple-mobile-web-app-capable content=yes><meta name=apple-mobile-web-app-title content=Approvals>"
            f"<link rel=manifest href=/manifest.webmanifest><link rel=apple-touch-icon href=/static/icon-192.png>"
            f'<link rel=stylesheet nonce="{e(nonce)}" href=/static/app.css><title>{e(title)}</title>'
            f"<main>{body}</main>{tags}")


def _dl(rows):
    items = "".join(f"<div><dt>{e(k)}</dt><dd>{e(str(v))}</dd></div>" for k, v in rows if v not in (None, "", []))
    return f'<section class=facts><dl>{items}</dl></section>'


def _join(v):
    return ", ".join(v) if isinstance(v, list) else v


def _facts(card):
    r, s = card["request"], card["summary"]
    a, tool = r["args"], r["tool"]
    if tool == "mail_send-email":
        return (_dl([("To", _join(a.get("to"))), ("Cc", _join(a.get("cc"))), ("From", a.get("account")),
                     ("Subject", a.get("subject"))]), a.get("body", ""))
    if tool == "mail_reply-to-message":
        return (_dl([("Action", "Reply all" if a.get("replyAll") else "Reply"), ("To message", a.get("id"))]), a.get("body", ""))
    if tool == "messages_send_raw":
        return (_dl([("To", s.get("to")), ("Number", a.get("handle"))]), a.get("text", ""))
    if tool == "shortcuts_run_gated":
        return (_dl([("Shortcut", a.get("name")), ("What it does", s.get("note"))]), a.get("input", ""))
    return _dl([(k, str(v)) for k, v in a.items()]), ""


FLAG_TEXT = {"hidden-direction-characters": "Hidden text-direction characters", "lookalike-domain": "Look-alike domain",
             "not-in-contacts": "Recipient not in Contacts"}


def render_card(card, nonce):
    facts, body = _facts(card)
    live = card["status"] == "pending"
    flags = "".join(f'<span class=flag>{e(FLAG_TEXT.get(f, f))}</span>' for f in card.get("flags", []))
    ctx = card["summary"].get("original") or card["summary"].get("recipients") or ""
    controls = ('<div class=slide id=slide role=slider aria-label="Slide to send"><span>Slide to send</span>'
                '<div class=knob id=knob>&rarr;</div></div><button class=deny id=deny>Deny</button>') if live else ""
    total = max(1, int((card.get("expires_at") or 0) - (card.get("created_at") or 0)))
    noun = "action" if card["kind"] == "shortcut" else "send"
    head = (f'<h1>Approve this {e(card["kind"])} {noun}?</h1><span class="pill {e(card["status"])}" id=pill>{e(card["status"])}</span>'
            f'<div class=bar><i id=bar></i></div>')
    note = f'<p class=ctx>{e(ctx)}</p>' if ctx else ""
    return _page("Approve send", (
        f'<div id=card data-aid="{e(card["id"])}" data-expires="{e(str(card["expires_at"]))}" data-total="{total}" '
        f'data-live="{"1" if live else "0"}">{head}{facts}<div class=flags>{flags}</div>'
        f'<pre class=msg>{e(body)}</pre>{note}'
        f'<div class=fp>Request {e(card["fingerprint"])}</div>{controls}<div class=status id=status></div></div>'), nonce,
        scripts=("approve.js",))


STATUS_CHIPS = [("waiting", "Waiting"), ("sent", "Sent"), ("denied", "Denied"), ("expired", "Expired"), ("failed", "Failed")]
KIND_CHIPS = [("mail", "Mail"), ("messages", "Messages"), ("shortcut", "Shortcuts")]
ICON = {"mail": "&#9993;", "messages": "&#128172;", "shortcut": "&#9889;"}


def ago(now, ts):
    d = max(0, int(now - ts))
    if d < 60:
        return "just now"
    if d < 3600:
        return f"{d // 60} min ago"
    if d < 86400:
        return f"{d // 3600} h ago"
    return time.strftime("%b %-d", time.localtime(ts))


def _row(x, now):
    a = x.get("args") or {}
    s = x.get("summary") or {}
    who = _join(a.get("to")) or s.get("to") or a.get("handle") or a.get("name") or x["kind"]
    preview = a.get("subject") or a.get("body") or a.get("text") or ""
    preview = " ".join(str(preview).split())[:90]
    st = x.get("status", "pending")
    return (f'<li><a class=row href="/a/{e(x["id"])}"><span class=ico>{ICON.get(x["kind"], "")}</span>'
            f'<span class=txt><b>{e(str(who))}</b><small>{e(preview)}</small></span>'
            f'<span class=meta><span class="pill {e(st)}">{e(st)}</span><small>{e(ago(now, x["created_at"]))}</small></span></a></li>')


def _qs(**params):
    from urllib.parse import urlencode
    clean = {k: v for k, v in params.items() if v not in (None, "", 1)}
    return "/?" + urlencode(clean) if clean else "/"


def render_home(waiting, result, query, nonce, now=None):
    """waiting: pinned requests (page 1, unfiltered). result: approvals.browse(). query: validated filters."""
    now = now or time.time()
    st, kind, q, page = query.get("status"), query.get("kind"), query.get("q", ""), result["page"]

    def chip(value, label, key):
        cur = query.get(key)
        href = _qs(**{**{k: query.get(k) for k in ("status", "kind", "q")}, key: None if cur == value else value})
        return f'<a class="chip{" on" if cur == value else ""}" href="{e(href)}">{e(label)}</a>'

    chips = "".join(chip(v, l, "status") for v, l in STATUS_CHIPS) + "".join(chip(v, l, "kind") for v, l in KIND_CHIPS)
    hidden = "".join(f'<input type=hidden name={k} value="{e(query[k])}">' for k in ("status", "kind") if query.get(k))
    search = (f'<form class=search method=get action=/>{hidden}<input type=search name=q value="{e(q)}" '
              f'placeholder="Search recipient, subject, text" autocomplete=off><button>Search</button></form>')
    pinned = ""
    if waiting:
        pinned = f'<h2>Waiting for you</h2><ul class=rows>{"".join(_row(x, now) for x in waiting)}</ul>'
    items = "".join(_row(x, now) for x in result["items"])
    empty = "<li class=empty>No requests match.</li>" if not items else ""
    base = {k: query.get(k) for k in ("status", "kind", "q")}
    newer = f'<a href="{e(_qs(**base, page=page - 1))}">&larr; Newer</a>' if page > 1 else "<span></span>"
    older = f'<a href="{e(_qs(**base, page=page + 1))}">Older &rarr;</a>' if page < result["pages"] else "<span></span>"
    pager = (f'<nav class=pager>{newer}<span>Page {page} of {result["pages"]}</span>{older}</nav>'
             if result["pages"] > 1 else f'<p class=count>{result["total"]} request{"s" if result["total"] != 1 else ""}</p>')
    title = "Results" if (st or kind or q) else "History"
    return _page("Approvals", (
        '<nav class=top><a href=/>Approvals</a><a href=/devices>Devices</a></nav>'
        f'{search}<div class=chips>{chips}</div>{pinned}<h2>{title}</h2><ul class=rows>{items}{empty}</ul>{pager}'), nonce)


def render_enroll(nonce):
    return _page("Enrol this device", (
        '<h1>Enrol this device</h1><p>Run <code>cider-bridgectl enroll &lt;name&gt;</code> on the Mac, then enter the code.</p>'
        '<input type=text id=code placeholder="XXXX-XXXX" autocapitalize=characters autocomplete=off>'
        '<button class=primary id=go>Create passkey</button><div class=status id=status></div>'), nonce, scripts=("enroll.js",))


def render_devices(devices, nonce):
    rows = "".join(
        f'<li><b>{e(d["label"])}</b> <span class=ctx>added {e(time.strftime("%Y-%m-%d", time.localtime(d["added_at"])))}</span> '
        f'<button class=plain data-remove="{e(d["label"])}">Remove</button></li>' for d in devices) or "<li>No devices.</li>"
    return _page("Devices", (
        f'<nav><a href=/>Approvals</a><a href=/devices>Devices</a></nav><h1>Devices</h1><ul class=list id=list>{rows}</ul>'
        '<button class=plain id=notify>Enable notifications on this device</button><div class=status id=status></div>'),
        nonce, scripts=("devices.js",))
