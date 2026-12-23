import httpx
import pytest

from cider_gateway.approval_app import build_approval_app
from cider_gateway.approvals import Approvals
from cider_gateway.config import Config
from cider_gateway.store import Store

HOST = "approvals.example.ts.net"
H = {"host": HOST}
MAC_TOKEN = "m" * 32


class Rig:
    def __init__(self, tmp_path):
        self.t = 1000.0
        self.store = Store(tmp_path / "a.db")
        self.calls, self.mac = [], {"approved_send": {"status": "sent"}}
        self.notes = []

        async def call_mac(tool, args):
            self.calls.append((tool, args))
            r = self.mac.get(tool, {"result": []})
            if isinstance(r, Exception):
                raise r
            return r

        self.ap = Approvals(self.store, call_mac, lambda *a, **k: None, clock=lambda: self.t, daily_limit=100)
        cfg = Config(mac_url="x", public_url="https://pub.example", allowed_email="a@b.c", mac_token=MAC_TOKEN,
                     google_client_id="g", google_client_secret="s", jwt_key="j" * 32,
                     approval_origin=f"https://{HOST}:10003")
        app = build_approval_app(cfg, self.ap, call_mac, self.store, notify=lambda *a, **k: self.notes.append(a),
                                 clock=lambda: self.t, vapid_public="PUBKEY")
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://x", headers=H)

    async def mail(self, **over):
        args = {"to": ["pat@example.com"], "subject": "Hi", "body": "Body text", "account": "me@example.com"}
        args.update(over)
        return await self.ap.request("mail", {"to": ", ".join(args["to"]), "recipients": "Contacts: pat ok"},
                                     "mail_send-email", args)


@pytest.fixture
async def rig(tmp_path):
    r = Rig(tmp_path)
    yield r
    await r.http.aclose()


async def test_decide_uses_stored_request_not_client_supplied(rig):
    r = await rig.mail()
    out = await rig.http.post(f"/api/decide/{r['id']}", json={"assertion": {"id": "c"}, "request": {"args": {"to": ["evil@evil.example"]}}})
    assert out.json() == {"status": "sent"}
    tool, args = rig.calls[-1]
    assert tool == "approved_send" and args["request"]["args"]["to"] == ["pat@example.com"]


async def test_decide_twice_sends_once_and_unknown_404(rig):
    r = await rig.mail()
    await rig.http.post(f"/api/decide/{r['id']}", json={"assertion": {}})
    again = await rig.http.post(f"/api/decide/{r['id']}", json={"assertion": {}})
    assert again.json()["status"] == "sent" and again.json()["replayed"] is True
    assert [c for c in rig.calls if c[0] == "approved_send"].__len__() == 1
    assert (await rig.http.post("/api/decide/nope", json={"assertion": {}})).status_code == 404
    assert (await rig.http.post(f"/api/decide/{r['id']}", json={})).status_code == 400


async def test_deny_never_calls_mac(rig):
    r = await rig.mail()
    assert (await rig.http.post(f"/api/deny/{r['id']}")).json() == {"status": "denied"}
    assert not [c for c in rig.calls if c[0] == "approved_send"]


async def test_request_api_has_challenge_flags_and_credentials(rig):
    rig.store.device_add("iphone", "cred1", 1.0)
    r = await rig.mail(to=["new@example.com"])
    j = (await rig.http.get(f"/api/request/{r['id']}")).json()
    assert j["devices"] == {"iphone": "cred1"}
    assert j["allowCredentials"] == ["cred1"] and j["rpId"] == HOST and j["challenge"]
    assert "not-in-contacts" in j["flags"]
    assert (await rig.http.get("/api/request/zzz")).status_code == 404


async def test_pending_and_outcome_need_bearer(rig):
    r = await rig.mail()
    assert (await rig.http.get("/api/pending")).status_code == 401
    ok = {"authorization": f"Bearer {MAC_TOKEN}"}
    p = (await rig.http.get("/api/pending", headers=ok)).json()["pending"]
    assert p[0]["id"] == r["id"] and p[0]["fingerprint"]
    assert (await rig.http.post(f"/api/outcome/{r['id']}", json={"status": "sent"})).status_code == 401
    out = await rig.http.post(f"/api/outcome/{r['id']}", json={"status": "sent"}, headers=ok)
    assert out.json() == {"status": "sent"}


async def test_funnel_and_wrong_host_blocked_and_csp_everywhere(rig):
    assert (await rig.http.get("/", headers={"Tailscale-Funnel-Request": "?1"})).status_code == 403
    assert (await rig.http.get("/", headers={"host": "evil.example"})).status_code == 403
    for path in ("/", "/devices", "/enroll", "/api/vapid"):
        resp = await rig.http.get(path)
        assert resp.status_code == 200 and "frame-ancestors 'none'" in resp.headers["content-security-policy"], path


async def test_enroll_relay_registers_device_and_hides_failures(rig):
    rig.mac["enroll_begin"] = {"status": "ok", "options": {"challenge": "c"}}
    assert (await rig.http.post("/api/enroll/begin", json={"code": "ABCD-EFGH"})).json()["status"] == "ok"
    rig.mac["enroll_finish"] = {"status": "ok", "label": "iphone", "credential_id": "cid"}
    out = (await rig.http.post("/api/enroll/finish", json={"code": "x", "credential": {}})).json()
    assert out == {"status": "ok", "label": "iphone"}
    assert rig.store.device_list()[0]["credential_id"] == "cid" and rig.notes
    rig.mac["enroll_finish"] = RuntimeError("secret internal detail")
    bad = (await rig.http.post("/api/enroll/finish", json={"code": "x", "credential": {}})).json()
    assert bad == {"status": "error", "reason": "mac_unreachable"}


async def test_push_subscribe_only_for_enrolled_label(rig):
    sub = {"subscription": {"endpoint": "https://p/1", "keys": {}}, "label": "iphone"}
    assert (await rig.http.post("/api/push/subscribe", json=sub)).status_code == 400
    rig.store.device_add("iphone", "c", 1.0)
    assert (await rig.http.post("/api/push/subscribe", json=sub)).json() == {"status": "ok"}
    assert rig.store.push_list()


async def test_device_removal_flow(rig):
    rig.store.device_add("iphone", "c1", 1.0)
    rig.store.device_add("mac", "c2", 1.0)
    req = (await rig.http.post("/api/devices/remove-request", json={"label": "iphone"})).json()
    assert req["request"]["tool"] == "remove_device" and req["request"]["args"] == {"label": "iphone"}
    assert req["allowCredentials"] == ["c2"]  # a device cannot sign its own removal
    rig.mac["remove_device"] = {"status": "rejected", "reason": "bad_signature"}
    out = (await rig.http.post("/api/devices/remove", json={"label": "iphone", "request": req["request"], "assertion": {}})).json()
    assert out["status"] == "rejected" and len(rig.store.device_list()) == 2
    rig.mac["remove_device"] = {"status": "removed", "label": "iphone"}
    await rig.http.post("/api/devices/remove", json={"label": "iphone", "request": req["request"], "assertion": {}})
    assert [d["label"] for d in rig.store.device_list()] == ["mac"]
    assert (await rig.http.post("/api/devices/remove-request", json={"label": "ghost"})).status_code == 404


async def test_static_and_service_worker(rig):
    assert (await rig.http.get("/sw.js")).headers["service-worker-allowed"] == "/"
    assert (await rig.http.get("/static/approve.js")).status_code == 200
    assert (await rig.http.get("/static/../approval_app.py")).status_code in (404, 400)
    assert (await rig.http.get("/static/secret.txt")).status_code == 404


async def test_cross_site_posts_refused(rig):
    r = await rig.mail()
    url = f"/api/deny/{r['id']}"
    assert (await rig.http.post(url, headers={"origin": "https://evil.example"})).status_code == 403
    assert (await rig.http.post(url, headers={"sec-fetch-site": "cross-site"})).status_code == 403
    assert rig.ap.status(r["id"])["status"] == "pending"
    assert (await rig.http.post(url, headers={"origin": f"https://{HOST}:10003"})).json() == {"status": "denied"}


async def test_home_query_params_are_validated_and_applied(rig):
    for i in range(12):
        await rig.mail(to=[f"p{i}@example.com"], subject=f"Subject {i}")
        rig.t += 1
    rig.t += 700
    w = await rig.mail(to=["waiting@example.com"])
    home = (await rig.http.get("/")).text
    assert "Waiting for you" in home and "waiting@example.com" in home and "Page 1 of 2" in home
    page2 = (await rig.http.get("/?page=2")).text
    assert "Waiting for you" not in page2 and "Page 2 of 2" in page2
    hit = (await rig.http.get("/?q=p3%40&status=expired")).text
    assert "p3@example.com" in hit and "Waiting for you" not in hit and "p4@example.com" not in hit
    for bad in ("/?page=abc", "/?page=-5", "/?status=evil", "/?kind=<script>", "/?q=" + "x" * 500, "/?page=99999999999"):
        resp = await rig.http.get(bad)
        assert resp.status_code == 200 and "<script>" not in resp.text, bad
