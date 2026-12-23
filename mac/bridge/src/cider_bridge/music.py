"""Apple Music app control on the Mac (library only): now playing, search, play, pause/skip, volume.
Runs JXA via osascript; user text is passed as a JSON argument, never spliced into the script."""
import json
import subprocess

_COMMON = "const M = Application('Music'); const a = JSON.parse(argv[0]);\n"
_TRACK = "t => ({id: t.persistentID(), name: t.name(), artist: t.artist(), album: t.album()})"
_SCRIPTS = {
    "status": _COMMON + f"""const track = (() => {{ try {{ return ({_TRACK})(M.currentTrack()); }} catch (e) {{ return null; }} }})();
return JSON.stringify({{state: M.playerState(), volume: M.soundVolume(), track: track}});""",
    "search": _COMMON + f"""const hits = M.search(M.libraryPlaylists[0], {{for: a.query}});
return JSON.stringify(hits.slice(0, a.limit).map({_TRACK}));""",
    "playlists": _COMMON + "return JSON.stringify(M.userPlaylists().map(p => ({name: p.name(), tracks: p.tracks.length})));",
    "play_track": _COMMON + """const hits = M.libraryPlaylists[0].tracks.whose({persistentID: a.id})();
if (hits.length === 0) throw new Error('track not found');
hits[0].play(); return JSON.stringify({ok: true, name: hits[0].name()});""",
    "play_playlist": _COMMON + """const p = M.userPlaylists.byName(a.name); p.play(); return JSON.stringify({ok: true, name: p.name()});""",
    "control": _COMMON + """if (a.command === 'play') M.play(); else if (a.command === 'pause') M.pause();
else if (a.command === 'next') M.nextTrack(); else if (a.command === 'previous') M.previousTrack();
return JSON.stringify({ok: true, command: a.command});""",
    "volume": _COMMON + "M.soundVolume = a.level; return JSON.stringify({ok: true, volume: a.level});",
}
COMMANDS = ("play", "pause", "next", "previous")


def build_script(action: str, args: dict) -> str:
    if action not in _SCRIPTS:
        raise ValueError(f"unsupported music action: {action}")
    return "function run(argv) {\n" + _SCRIPTS[action] + "\n}"


def _osascript(action, args):
    r = subprocess.run(["osascript", "-l", "JavaScript", "-e", build_script(action, args), json.dumps(args)],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "osascript failed").strip()[:300])
    return r.stdout


def _call(action, args, runner):
    return json.loads((runner or _osascript)(action, args))


def _text(v, what, limit=100):
    v = (v or "").strip()
    if not v or len(v) > limit:
        raise ValueError(f"{what} must be 1-{limit} characters")
    return v


def status(runner=None):
    return _call("status", {}, runner)


def search(query, limit=10, runner=None):
    return _call("search", {"query": _text(query, "query"), "limit": max(1, min(limit, 25))}, runner)


def playlists(runner=None):
    return _call("playlists", {}, runner)


def play_track(track_id, runner=None):
    tid = _text(track_id, "track id", 40)
    if not tid.isalnum():
        raise ValueError("invalid track id")
    return _call("play_track", {"id": tid}, runner)


def play_playlist(name, runner=None):
    return _call("play_playlist", {"name": _text(name, "playlist name", 200)}, runner)


def control(command, runner=None):
    if command not in COMMANDS:
        raise ValueError(f"command must be one of: {', '.join(COMMANDS)}")
    return _call("control", {"command": command}, runner)


def set_volume(level, runner=None):
    if isinstance(level, bool) or not isinstance(level, (int, float)) or not 0 <= level <= 100:
        raise ValueError("volume must be 0-100")
    return _call("volume", {"level": int(level)}, runner)
