import io
import json
import urllib.error

import pytest

from cider_bridge import hue
from cider_bridge.hue import HueError

LIGHT = {"id": "L1", "metadata": {"name": "Desk Lamp"}, "on": {"on": True}, "dimming": {"brightness": 50.0}, "color_temperature": {"mirek": 300}}
ROOM = {"id": "R1", "metadata": {"name": "Office"}, "services": [{"rid": "G1", "rtype": "grouped_light"}]}
SCENE = {"id": "S1", "metadata": {"name": "Unwind"}, "group": {"rid": "R1"}}


def fake(seen):
    def op(req, timeout=0):
        seen.append((req.method, req.full_url.split("/resource")[1], req.headers.get("Hue-application-key"), json.loads(req.data) if req.data else None))
        kind = req.full_url.rsplit("/", 1)[1]
        data = {"light": [LIGHT], "room": [ROOM], "scene": [SCENE]}.get(kind, [])
        return io.BytesIO(json.dumps({"data": data}).encode())
    return op


KW = dict(key="k", host="h")


def test_list_shapes():
    d = hue.list_all(opener=fake([]), **KW)
    assert d["lights"][0] == {"id": "L1", "name": "Desk Lamp", "on": True, "brightness": 50.0, "color_temperature_mirek": 300, "supports": ["dimming", "color_temperature"]}
    assert d["rooms"] == [{"name": "Office", "group_id": "G1"}] and d["scenes"][0]["room_id"] == "R1"


def test_set_light_and_room_and_scene_requests():
    seen = []
    hue.set_light("L1", on=True, brightness=40, mirek=400, opener=fake(seen), **KW)
    hue.set_light("G1", group=True, on=False, opener=fake(seen), **KW)
    hue.recall_scene("S1", opener=fake(seen), **KW)
    assert seen[0] == ("PUT", "/light/L1", "k", {"on": {"on": True}, "dimming": {"brightness": 40.0}, "color_temperature": {"mirek": 400}})
    assert seen[1][1] == "/grouped_light/G1" and seen[1][3] == {"on": {"on": False}}
    assert seen[2][1:] == ("/scene/S1", "k", {"recall": {"action": "active"}})


def test_validation():
    for kw in (dict(), dict(brightness=101), dict(brightness=-1), dict(mirek=100), dict(xy=[2, 0]), dict(xy=[0.1])):
        with pytest.raises(HueError):
            hue.build_state(**kw)
    assert hue.build_state(brightness=0)["on"] == {"on": False}
    for bad in ("", "a/b", "x" * 65):
        with pytest.raises(HueError):
            hue.set_light(bad, on=True, opener=fake([]), **KW)
        with pytest.raises(HueError):
            hue.recall_scene(bad, opener=fake([]), **KW)


def test_errors_are_readable():
    def down(req, timeout=0):
        raise urllib.error.URLError("x")
    def bad(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 403, "x", {}, io.BytesIO(b""))
    with pytest.raises(HueError, match="not reachable"):
        hue.list_all(opener=down, **KW)
    with pytest.raises(HueError, match="403"):
        hue.list_all(opener=bad, **KW)
