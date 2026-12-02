from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from cider_gateway.app import INSTRUCTIONS, build_app
from cider_gateway.guide import load_guide
from tests.conftest import serve


def test_guide_is_packaged_and_complete():
    g = load_guide()
    for must in ("Lists are status", "Done when:", "End-of-day triage", "Client registry", "mail_send"):
        assert must in g


async def test_guide_tool_and_server_instructions(fake_mac, make_cfg):
    cfg = make_cfg(fake_mac)
    srv, t = serve(build_app(cfg), cfg.port)
    try:
        async with Client(StreamableHttpTransport(f"http://127.0.0.1:{cfg.port}/mcp")) as c:
            assert "reminders_system_guide" in (c.initialize_result.instructions or "")
            r = await c.call_tool("reminders_system_guide", {})
            assert "Lists are status" in r.content[0].text
            names = [x.name for x in await c.list_tools()]
            assert "reminders_system_guide" in names
    finally:
        srv.should_exit = True
        t.join(timeout=5)
    assert "reminders_system_guide" in INSTRUCTIONS
