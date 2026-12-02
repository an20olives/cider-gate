import httpx

from cider_gateway.app import build_app
from cider_gateway.approvals import Approvals
from cider_gateway.store import Store


async def test_http_flow_get_is_safe_post_executes(fake_mac, make_cfg, tmp_path):
    calls, sent = [], []

    async def call_mac(tool, args):
        calls.append((tool, args))
        return {}

    store = Store(":memory:")
    ap = Approvals(store, call_mac, lambda t, m, click=None: sent.append(click), public_url="https://pi.example.ts.net")
    app = build_app(make_cfg(fake_mac), store=store, approvals=ap)
    r = await ap.request("messages", {"to": "Mia", "body": "hi"}, "send_message", {"to": "Mia", "body": "hi"})
    path = sent[0].replace("https://pi.example.ts.net", "")
    tok = path.split("t=")[1]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://pi.example.ts.net") as c:
        g = await c.get(path)
        assert g.status_code == 200 and "Mia" in g.text and calls == []
        assert "no-store" in g.headers["cache-control"]
        bad = await c.post(f"/approve/{r['id']}", data={"t": "wrong", "action": "approve"})
        assert bad.status_code == 403 and calls == []
        ok = await c.post(f"/approve/{r['id']}", data={"t": tok, "action": "approve"})
        assert ok.status_code == 200 and "sent" in ok.text.lower() and len(calls) == 1
        unknown = await c.get("/approve/nope?t=x")
        assert unknown.status_code == 404
