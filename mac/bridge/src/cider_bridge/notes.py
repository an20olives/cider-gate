"""Apple Notes: search, read, list folders, create, append, update, delete (to Recently Deleted). No move/purge.
Runs JXA via osascript; user text is passed as a JSON argument, never spliced into the script."""
import json
import subprocess

MAX_QUERY, MAX_BODY, MAX_READ = 100, 50_000, 20_000

_COMMON = "const Notes = Application('Notes'); const a = JSON.parse(argv[0]);\n"
_SCRIPTS = {
    "folders": _COMMON + "return JSON.stringify(Notes.folders().map(f => ({id: f.id(), name: f.name(), notes: f.notes.length})));",
    "search": _COMMON + """const hits = Notes.notes.whose({_or: [{name: {_contains: a.query}}, {plaintext: {_contains: a.query}}]})();
return JSON.stringify(hits.slice(0, a.limit).map(n => ({id: n.id(), name: n.name(), folder: n.container().name(),
  modified: n.modificationDate().toISOString(), snippet: n.plaintext().slice(0, 200)})));""",
    "read": _COMMON + """const n = Notes.notes.byId(a.id);
return JSON.stringify({id: n.id(), name: n.name(), folder: n.container().name(),
  modified: n.modificationDate().toISOString(), text: n.plaintext().slice(0, a.max)});""",
    "append": _COMMON + """const n = Notes.notes.byId(a.id);
n.body = n.body() + a.html;
return JSON.stringify({id: n.id(), name: n.name()});""",
    "update": _COMMON + """const n = Notes.notes.byId(a.id);
n.body = a.html;
return JSON.stringify({id: n.id(), name: n.name()});""",
    "delete": _COMMON + """const n = Notes.notes.byId(a.id);
const info = {id: n.id(), name: n.name()};
Notes.delete(n);
return JSON.stringify(info);""",
    "create": _COMMON + """const props = {body: a.html};
const target = a.folder ? Notes.folders.byName(a.folder) : Notes.defaultAccount().folders.byName('Notes');
const n = Notes.Note(props); target.notes.push(n);
return JSON.stringify({id: n.id(), name: n.name()});""",
}


def build_script(action: str, args: dict) -> str:
    if action not in _SCRIPTS:
        raise ValueError(f"unsupported notes action: {action}")
    return "function run(argv) {\n" + _SCRIPTS[action] + "\n}"


def encode_args(args: dict) -> str:
    return json.dumps(args)


def _osascript(action: str, args: dict) -> str:
    r = subprocess.run(["osascript", "-l", "JavaScript", "-e", build_script(action, args), encode_args(args)],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "osascript failed").strip()[:300])
    return r.stdout


def _call(action, args, runner):
    return json.loads((runner or _osascript)(action, args))


def _check_query(q):
    q = (q or "").strip()
    if not q or len(q) > MAX_QUERY:
        raise ValueError(f"query must be 1-{MAX_QUERY} characters")
    return q


def list_folders(runner=None):
    return _call("folders", {}, runner)


def search_notes(query, limit=10, runner=None):
    return _call("search", {"query": _check_query(query), "limit": max(1, min(limit, 25))}, runner)


def read_note(note_id, runner=None):
    if not note_id or len(note_id) > 300:
        raise ValueError("invalid note id")
    return _call("read", {"id": note_id, "max": MAX_READ}, runner)


def create_note(title, body, folder=None, runner=None):
    title = (title or "").strip()
    if not title or len(title) > 200 or len(body or "") > MAX_BODY:
        raise ValueError("title required (max 200 chars); body max 50,000 chars")
    html = "".join(f"<div>{_esc(line) or '<br>'}</div>" for line in (body or "").splitlines()) or "<div><br></div>"
    return _call("create", {"title": title, "html": f"<h1>{_esc(title)}</h1>{html}", "folder": folder}, runner)


def _check_id(note_id):
    if not note_id or len(note_id) > 300:
        raise ValueError("invalid note id")
    return note_id


def _html(text):
    return "".join(f"<div>{_esc(line) or '<br>'}</div>" for line in (text or "").splitlines()) or "<div><br></div>"


def append_note(note_id, text, runner=None):
    if not (text or "").strip() or len(text) > MAX_BODY:
        raise ValueError(f"text required (max {MAX_BODY} characters)")
    return _call("append", {"id": _check_id(note_id), "html": _html(text)}, runner)


def update_note(note_id, title=None, body=None, runner=None):
    """Replace the whole note. Notes shows the first line as the title, so a new title becomes an <h1> first line."""
    if title is None and body is None:
        raise ValueError("give a title, a body, or both")
    title = (title or "").strip() if title is not None else None
    if title is not None and (not title or len(title) > 200):
        raise ValueError("title must be 1-200 characters")
    if body is not None and len(body) > MAX_BODY:
        raise ValueError(f"body max {MAX_BODY} characters")
    if title is None or body is None:  # keep the part we were not given
        cur = read_note(note_id, runner)
        lines = (cur.get("text") or "").split("\n", 1)
        title = title if title is not None else lines[0]
        body = body if body is not None else (lines[1] if len(lines) > 1 else "")
    return _call("update", {"id": _check_id(note_id), "html": f"<h1>{_esc(title)}</h1>{_html(body)}"}, runner)


def delete_note(note_id, runner=None):
    """Moves the note to Recently Deleted (recoverable for 30 days)."""
    return _call("delete", {"id": _check_id(note_id)}, runner)


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
