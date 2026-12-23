"""Philips Hue lights via the bridge's local API (v2). Lights and scenes only; no pairing, no config, no deletes."""
from __future__ import annotations

import json
import ssl
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

SUPPORT = Path.home() / "Library" / "Application Support" / "CiderPress"
HOST_FILE = SUPPORT / "hue_bridge"


class HueError(Exception):
    pass


def _key() -> str:
    r = subprocess.run(["security", "find-generic-password", "-s", "cider-press", "-a", "hue-app-key", "-w"], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        raise HueError("Hue is not paired (no app key in the Keychain).")
    return r.stdout.strip()


def _host() -> str:
    try:
        return HOST_FILE.read_text().strip()
    except OSError:
        raise HueError("Hue bridge address not set (hue_bridge file missing).") from None


def _ctx():
    c = ssl.create_default_context()
    c.check_hostname = False
    c.verify_mode = ssl.CERT_NONE  # bridge uses a private-CA cert; traffic stays on the home LAN
    return c


def _call(method, path, body=None, opener=None, key=None, host=None):
    req = urllib.request.Request(f"https://{host or _host()}/clip/v2/resource{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"hue-application-key": key or _key(), "Content-Type": "application/json"})
    try:
        with (opener or (lambda r, timeout: urllib.request.urlopen(r, timeout=timeout, context=_ctx())))(req, timeout=10) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise HueError(f"Hue bridge error {e.code}") from e
    except (urllib.error.URLError, OSError) as e:
        raise HueError("Hue bridge is not reachable.") from e


def list_all(**kw) -> dict:
    lights = _call("GET", "/light", **kw)["data"]
    rooms = _call("GET", "/room", **kw)["data"]
    scenes = _call("GET", "/scene", **kw)["data"]
    return {
        "lights": [{"id": x["id"], "name": x["metadata"]["name"], "on": x["on"]["on"],
                    "brightness": (x.get("dimming") or {}).get("brightness"),
                    "color_temperature_mirek": (x.get("color_temperature") or {}).get("mirek"),
                    "supports": [k for k in ("dimming", "color_temperature", "color") if k in x]} for x in lights],
        "rooms": [{"name": x["metadata"]["name"],
                   "group_id": next((s["rid"] for s in x.get("services", []) if s["rtype"] == "grouped_light"), None)} for x in rooms],
        "scenes": [{"id": x["id"], "name": x["metadata"]["name"], "room_id": x["group"]["rid"]} for x in scenes],
        "room_ids": {x["metadata"]["name"]: x["id"] for x in rooms},
    }


def build_state(on=None, brightness=None, mirek=None, xy=None) -> dict:
    body: dict = {}
    if on is not None:
        body["on"] = {"on": bool(on)}
    if brightness is not None:
        if not 0 <= brightness <= 100:
            raise HueError("brightness must be 0-100")
        body["dimming"] = {"brightness": float(max(brightness, 0.1)) if brightness else 0.1}
        if brightness == 0:
            body["on"] = {"on": False}
    if mirek is not None:
        if not 153 <= mirek <= 500:
            raise HueError("color temperature (mirek) must be 153 (cool) to 500 (warm)")
        body["color_temperature"] = {"mirek": int(mirek)}
    if xy is not None:
        if len(xy) != 2 or not all(0 <= v <= 1 for v in xy):
            raise HueError("xy must be two numbers between 0 and 1")
        body["color"] = {"xy": {"x": xy[0], "y": xy[1]}}
    if not body:
        raise HueError("nothing to change: give on, brightness, mirek or xy")
    return body


def set_light(light_id: str, group: bool = False, on=None, brightness=None, mirek=None, xy=None, **kw) -> dict:
    if not light_id or len(light_id) > 64 or "/" in light_id:
        raise HueError("invalid id")
    _call("PUT", f"/{'grouped_light' if group else 'light'}/{light_id}", build_state(on, brightness, mirek, xy), **kw)
    return {"ok": True}


def recall_scene(scene_id: str, **kw) -> dict:
    if not scene_id or len(scene_id) > 64 or "/" in scene_id:
        raise HueError("invalid id")
    _call("PUT", f"/scene/{scene_id}", {"recall": {"action": "active"}}, **kw)
    return {"ok": True}
