import json

import pytest

from cider_bridge import music


def cap():
    calls = []

    def runner(action, args):
        calls.append((action, args))
        return json.dumps({"ok": True})
    return calls, runner


def test_text_is_data_not_script():
    nasty = 'x"); do shell script ("rm -rf /'
    for action in ("search", "play_playlist", "play_track", "control", "volume"):
        assert nasty not in music.build_script(action, {"query": nasty})
    with pytest.raises(ValueError):
        music.build_script("delete_library", {})


def test_calls_and_validation():
    calls, r = cap()
    music.search("daft punk", 99, r); music.play_playlist("Focus", r); music.play_track("ABC123", r)
    music.control("pause", r); music.set_volume(30, r); music.status(r)
    assert calls[0] == ("search", {"query": "daft punk", "limit": 25}) and calls[1] == ("play_playlist", {"name": "Focus"})
    assert calls[2][1] == {"id": "ABC123"} and calls[3][1] == {"command": "pause"} and calls[4][1] == {"level": 30}
    for bad in (lambda: music.search(" ", 5, r), lambda: music.play_track("a'b", r), lambda: music.control("quit", r),
                lambda: music.set_volume(101, r), lambda: music.set_volume(True, r), lambda: music.play_playlist("x" * 201, r)):
        with pytest.raises(ValueError):
            bad()
