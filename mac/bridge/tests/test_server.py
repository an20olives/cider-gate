import asyncio
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from cider_bridge.config import Config
from cider_bridge.server import TailscaleUnavailable, build_app, tailscale_ipv4

FIXTURE = str(Path(__file__).parent / "fixtures" / "echo_server.py")
TOKEN = "t" * 32


def make_runner(outputs):
    seq = list(outputs)

    def run():
        return seq.pop(0) if len(seq) > 1 else seq[0]

    return run


def test_tailscale_ip_waits_then_returns():
    sleeps = []
    run = make_runner([None, None, "100.64.0.5\n"])
    ip = tailscale_ipv4(timeout_s=5, run=run, sleep=sleeps.append, clock=iter(range(100)).__next__)
    assert ip == "100.64.0.5" and len(sleeps) == 2


def test_tailscale_ip_never_returns_non_100():
    run = make_runner(["203.0.113.5\n"])
    with pytest.raises(TailscaleUnavailable):
        tailscale_ipv4(timeout_s=3, run=run, sleep=lambda s: None, clock=iter(range(100)).__next__)


def test_tailscale_ip_rejects_100_outside_cgnat():
    run = make_runner(["100.200.0.1\n"])
    with pytest.raises(TailscaleUnavailable):
        tailscale_ipv4(timeout_s=3, run=run, sleep=lambda s: None, clock=iter(range(100)).__next__)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def served():
    cfg = Config(host="127.0.0.1", port=free_port(), token=TOKEN, upstream=[sys.executable, FIXTURE])
    server = uvicorn.Server(uvicorn.Config(build_app(cfg), host=cfg.host, port=cfg.port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield cfg
    server.should_exit = True
    t.join(timeout=5)


async def test_tools_list_proxied(served):
    url = f"http://127.0.0.1:{served.port}/mcp"
    async with Client(StreamableHttpTransport(url, headers={"Authorization": f"Bearer {TOKEN}"})) as c:
        names = [t.name for t in await c.list_tools()]
        result = await c.call_tool("echo", {"text": "hi"})
    assert "echo" in names
    assert result.data == "hi"


async def test_no_token_rejected_before_upstream(served):
    import httpx

    r = httpx.post(f"http://127.0.0.1:{served.port}/mcp", json={})
    assert r.status_code == 401


IFCONFIG = """lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384
\tinet 127.0.0.1 netmask 0xff000000
en0: flags=8863<UP,BROADCAST> mtu 1500
\tinet 203.0.113.20 netmask 0xffffff00 broadcast 203.0.113.255
utun4: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST> mtu 1280
\tinet 100.64.0.9 --> 100.64.0.9 netmask 0xffffffff
"""


def test_ifconfig_parse_finds_tailscale_address():
    from cider_bridge.server import parse_ifconfig_ips

    assert parse_ifconfig_ips(IFCONFIG) == ["127.0.0.1", "203.0.113.20", "100.64.0.9"]


def test_default_lookup_never_runs_tailscale_binary():
    import inspect

    from cider_bridge import server

    assert "MacOS/Tailscale" not in inspect.getsource(server)
    assert not hasattr(server, "TAILSCALE_APP_CLI")


async def test_native_tag_tool_is_exposed_alongside_proxied_tools(served):
    url = f"http://127.0.0.1:{served.port}/mcp"
    async with Client(StreamableHttpTransport(url, headers={"Authorization": f"Bearer {TOKEN}"})) as c:
        names = [t.name for t in await c.list_tools()]
    assert "reminders_native_tags" in names and "echo" in names


async def test_contacts_and_notes_tools_exposed_without_any_delete(served):
    url = f"http://127.0.0.1:{served.port}/mcp"
    async with Client(StreamableHttpTransport(url, headers={"Authorization": f"Bearer {TOKEN}"})) as c:
        names = [t.name for t in await c.list_tools()]
    for n in ("contacts_search", "notes_folders", "notes_search", "notes_read", "notes_create"):
        assert n in names
    assert not [n for n in names if "delete" in n or "trash" in n]


async def test_mail_server_is_mounted_under_prefix_next_to_apple_tools():
    fixture = str(Path(__file__).parent / "fixtures" / "fake_mail.py")
    cfg = Config(host="127.0.0.1", port=free_port(), token=TOKEN, upstream=[sys.executable, FIXTURE],
                 mail_upstream=[sys.executable, fixture])
    srv = uvicorn.Server(uvicorn.Config(build_app(cfg), host=cfg.host, port=cfg.port, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    try:
        async with Client(StreamableHttpTransport(f"http://127.0.0.1:{cfg.port}/mcp", headers={"Authorization": f"Bearer {TOKEN}"})) as c:
            names = [x.name for x in await c.list_tools()]
            r = await c.call_tool("mail_search-messages", {"query": "invoice"})
        assert "echo" in names and "mail_search-messages" in names and "mail_send-email" in names
        assert r.content[0].text == "found:invoice"
    finally:
        srv.should_exit = True
        t.join(timeout=5)


def test_default_config_pins_the_mail_server_version():
    from cider_bridge.config import load

    cfg = load(env={"CIDER_BRIDGE_TOKEN": "x" * 32}, keychain_reader=lambda: None)
    assert cfg.mail_upstream[-1] == "apple-mail-mcp@2.20.67"
