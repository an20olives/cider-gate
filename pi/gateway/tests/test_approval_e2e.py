import httpx
import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from cider_gateway.app import build_app, make_approval_app, make_call_mac
from cider_gateway.approvals import Approvals
from cider_gateway.store import Store
from tests.conftest import serve
from tests.fixtures import fake_mac as fm


@pytest.fixture
def rig(fake_mac, make_cfg):
    fm.SENT.clear(); fm.APPROVED.clear()
    cfg = make_cfg(fake_mac)
    store, notes = Store(":memory:"), []
    ap = Approvals(store, make_call_mac(cfg), lambda t, m, click=None: notes.append((t, m, click)))
    server, thread = serve(build_app(cfg, store=store, approvals=ap), cfg.port)
    approval = make_approval_app(cfg, store, ap)
    yield f"http://127.0.0.1:{cfg.port}/mcp", approval, ap, notes, cfg
    server.should_exit = True
    thread.join(timeout=5)


def host(cfg):
    from urllib.parse import urlparse
    return {"host": urlparse(cfg.approval_origin).hostname}


async def test_public_app_no_longer_serves_any_approval_route(rig):
    url, _, _, _, cfg = rig
    base = url.rsplit("/mcp", 1)[0]
    async with httpx.AsyncClient(base_url=base) as c:
        for path in ("/approve/abc", "/a/abc", "/enroll", "/devices", "/api/decide/abc"):
            assert (await c.get(path)).status_code in (404, 405), path


@pytest.mark.parametrize("tool,args,kind", [
    ("mail_send", {"to": ["Mia@Example.com"], "subject": "Deck", "body": "Soon"}, "mail"),
    ("messages_send", {"to": "Mia", "text": "late"}, "messages"),
    ("mail_reply", {"id": "42", "body": "ok"}, "mail"),
])
async def test_held_send_executes_only_with_the_signed_request_through_the_approval_app(rig, tool, args, kind):
    url, approval, ap, notes, cfg = rig
    async with Client(StreamableHttpTransport(url)) as c:
        held = (await c.call_tool(tool, args)).structured_content
    assert fm.SENT == [] and held["status"] == "pending"
    assert all("http" not in (m or "") and click is None for _, m, click in notes)  # no link, no token anywhere
    stored = ap.card(held["id"])["request"]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=approval), base_url="http://x", headers=host(cfg)) as c:
        out = (await c.post(f"/api/decide/{held['id']}", json={"assertion": {"id": "cred", "marker": 1}})).json()
    assert out == {"status": "sent"} and len(fm.SENT) == 1 and len(fm.APPROVED) == 1
    assert fm.APPROVED[0]["request"] == stored and fm.APPROVED[0]["assertion"] == {"id": "cred", "marker": 1}
    assert ap.status(held["id"])["status"] == "sent"
