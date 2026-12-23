"""The tailnet-only approval app: card, history, devices, enrolment relay, signed-decision relay."""
import hmac
import json
import secrets
import time
from pathlib import Path
from urllib.parse import urlparse

from starlette.applications import Starlette
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from starlette.routing import Route

from .approval_request import build_request, challenge_for, fingerprint
from .approvals import _b64
from .flags import risk_flags
from .ui import templates
from .web_security import GuardMiddleware, SameOriginPosts, new_nonce, security_headers

STATIC = Path(__file__).parent / "ui" / "static"
STATIC_FILES = {"app.css": "text/css", "common.js": "text/javascript", "approve.js": "text/javascript", "enroll.js": "text/javascript",
                "devices.js": "text/javascript", "icon-192.png": "image/png", "icon-512.png": "image/png"}
REMOVE_TTL_S = 300


def _addresses(request: dict) -> list[str]:
    a = request["args"]
    if request["kind"] != "mail":
        return []
    return [x for key in ("to", "cc", "bcc") for x in (a.get(key) or [])]


def build_approval_app(cfg, approvals, call_mac, store, notify=lambda *a, **k: None, clock=time.time, vapid_public=""):
    rp_id = urlparse(cfg.approval_origin).hostname or ""

    def page(body_fn, *a):
        nonce = new_nonce()
        return HTMLResponse(body_fn(*a, nonce), headers=security_headers(nonce))

    def api(data, status=200):
        return JSONResponse(data, status_code=status, headers=security_headers(new_nonce()))

    async def body_json(request):
        try:
            data = await request.json()
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def signers(exclude=None):
        """Passkeys that may sign, plus which device each belongs to so a device can use its own first."""
        devices = {d["label"]: d["credential_id"] for d in store.device_list() if d["label"] != exclude}
        return {"allowCredentials": list(devices.values()), "devices": devices, "rpId": rp_id}

    async def in_contacts(addrs):
        out = {}
        for a in addrs:
            try:
                res = await call_mac("contacts_search", {"query": a, "limit": 5})
                items = res.get("result", res) if isinstance(res, dict) else res
                out[a] = any(a.lower() in [e.lower() for e in (c.get("emails") or [])] for c in (items or []) if isinstance(c, dict))
            except Exception:
                out[a] = False
        return out

    async def flags_for(card):
        req = card["request"]
        addrs = _addresses(req)
        text = json.dumps(req["args"], ensure_ascii=False)
        return risk_flags(addrs, await in_contacts(addrs) if addrs else {}, text)

    async def home(request):
        qp = request.query_params
        status = qp.get("status") if qp.get("status") in ("waiting", "sent", "denied", "expired", "failed") else None
        kind = qp.get("kind") if qp.get("kind") in ("mail", "messages", "shortcut") else None
        q = (qp.get("q") or "").strip()[:100]
        try:
            pg = max(1, min(int(qp.get("page", "1")), 10_000))
        except ValueError:
            pg = 1
        query = {"status": status, "kind": kind, "q": q}
        result = approvals.browse(status, kind, q, pg)
        waiting = approvals.pending() if result["page"] == 1 and not (status or kind or q) else []
        return page(lambda r, nonce: templates.render_home(waiting, r, query, nonce, clock()), result)

    async def card_page(request):
        card = approvals.card(request.path_params["aid"])
        if not card:
            return PlainTextResponse("Not found", status_code=404)
        card["flags"] = await flags_for(card)
        return page(templates.render_card, card)

    async def api_request(request):
        card = approvals.card(request.path_params["aid"])
        if not card:
            return api({"status": "unknown"}, 404)
        card["flags"] = await flags_for(card)
        card.update(signers())
        return api(card)

    async def api_decide(request):
        data = await body_json(request)
        if not isinstance(data.get("assertion"), dict):
            return api({"status": "error", "reason": "malformed"}, 400)
        out = await approvals.decide_signed(request.path_params["aid"], data["assertion"])
        return api(out, 404 if out["status"] == "unknown" else 200)

    async def api_deny(request):
        out = approvals.deny(request.path_params["aid"])
        return api(out, 404 if out["status"] == "unknown" else 200)

    async def enroll_page(request):
        return page(templates.render_enroll)

    async def relay(tool, args):
        try:
            return await call_mac(tool, args)
        except Exception:
            return {"status": "error", "reason": "mac_unreachable"}

    async def enroll_begin(request):
        data = await body_json(request)
        return api(await relay("enroll_begin", {"code": str(data.get("code", ""))}))

    async def enroll_finish(request):
        data = await body_json(request)
        out = await relay("enroll_finish", {"code": str(data.get("code", "")), "credential": data.get("credential") or {}})
        if out.get("status") == "ok":
            store.device_add(out["label"], out["credential_id"], clock())
            notify("Cider Press", f"Device enrolled: {out['label']}")
        return api({k: v for k, v in out.items() if k in ("status", "reason", "label")})

    async def push_subscribe(request):
        data = await body_json(request)
        sub, label = data.get("subscription"), data.get("label")
        if not isinstance(sub, dict) or not sub.get("endpoint") or label not in [d["label"] for d in store.device_list()]:
            return api({"status": "error", "reason": "malformed"}, 400)
        store.push_put(label, sub)
        return api({"status": "ok"})

    async def devices_page(request):
        return page(templates.render_devices, store.device_list())

    async def remove_request(request):
        label = (await body_json(request)).get("label")
        if label not in [d["label"] for d in store.device_list()]:
            return api({"status": "error", "reason": "unknown_device"}, 404)
        r = build_request(secrets.token_urlsafe(16), "device", "remove_device", {"label": label}, clock(), REMOVE_TTL_S)
        return api({"request": r, "challenge": _b64(challenge_for(r)), "fingerprint": fingerprint(r),
                    **signers(exclude=label)})

    async def remove_device(request):
        data = await body_json(request)
        r, a, label = data.get("request"), data.get("assertion"), data.get("label")
        if not (isinstance(r, dict) and isinstance(a, dict) and (r.get("args") or {}).get("label") == label):
            return api({"status": "error", "reason": "malformed"}, 400)
        out = await relay("remove_device", {"request": r, "assertion": a})
        if out.get("status") == "removed":
            store.device_remove(label)
            notify("Cider Press", f"Device removed: {label}")
        return api(out)

    def bearer_ok(request):
        return hmac.compare_digest(request.headers.get("authorization", ""), f"Bearer {cfg.mac_token}")

    async def api_pending(request):
        if not bearer_ok(request):
            return api({"status": "unauthorized"}, 401)
        return api({"pending": approvals.pending()})

    async def api_outcome(request):
        if not bearer_ok(request):
            return api({"status": "unauthorized"}, 401)
        data = await body_json(request)
        return api(approvals.record_outcome(request.path_params["aid"], data.get("status"), data.get("error")))

    async def vapid(request):
        return api({"key": vapid_public})

    async def static(request):
        name = request.path_params["name"]
        if name not in STATIC_FILES:
            return PlainTextResponse("Not found", status_code=404)
        return FileResponse(STATIC / name, media_type=STATIC_FILES[name], headers={"Cache-Control": "no-store"})

    async def sw(request):
        return FileResponse(STATIC / "sw.js", media_type="text/javascript",
                            headers={"Cache-Control": "no-store", "Service-Worker-Allowed": "/"})

    async def manifest(request):
        return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")

    routes = [
        Route("/", home), Route("/a/{aid}", card_page), Route("/enroll", enroll_page), Route("/devices", devices_page),
        Route("/api/request/{aid}", api_request), Route("/api/decide/{aid}", api_decide, methods=["POST"]),
        Route("/api/deny/{aid}", api_deny, methods=["POST"]),
        Route("/api/enroll/begin", enroll_begin, methods=["POST"]), Route("/api/enroll/finish", enroll_finish, methods=["POST"]),
        Route("/api/push/subscribe", push_subscribe, methods=["POST"]),
        Route("/api/devices/remove-request", remove_request, methods=["POST"]),
        Route("/api/devices/remove", remove_device, methods=["POST"]),
        Route("/api/pending", api_pending), Route("/api/outcome/{aid}", api_outcome, methods=["POST"]),
        Route("/api/vapid", vapid), Route("/static/{name}", static), Route("/sw.js", sw), Route("/manifest.webmanifest", manifest),
    ]
    return GuardMiddleware(SameOriginPosts(Starlette(routes=routes), cfg.approval_origin), rp_id)
