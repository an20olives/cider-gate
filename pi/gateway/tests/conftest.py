import socket
import threading
import time

import pytest
import uvicorn

from tests.fixtures.fake_mac import app as fake_mac_app

MAC_TOKEN = "m" * 32


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def serve(asgi, port):
    server = uvicorn.Server(uvicorn.Config(asgi, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    return server, t


@pytest.fixture
def fake_mac():
    port = free_port()
    server, t = serve(fake_mac_app(MAC_TOKEN), port)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    t.join(timeout=5)


@pytest.fixture
def make_cfg():
    from cider_gateway.config import Config
    from cider_gateway.personal import Personal

    def _make(mac_url):
        return Config(mac_url=mac_url, public_url="https://pi.example.ts.net", allowed_email="me@example.com",
                      mac_token=MAC_TOKEN, google_client_id="gid", google_client_secret="gs", jwt_key="j" * 32,
                      port=free_port(), db_path=":memory:",
                      personal=Personal(
                          senders={"main": "me@example.com", "alternate": "me.alt@example.com"},
                          signatures={"main": "Alex Example\nt: 555-0100\ne: me@example.com",
                                      "alternate": "Alex Example\nt: 555-0100\ne: me.alt@example.com"}))

    return _make


def view(ap, aid):
    """Everything the approval card would show for a held send (summary + the exact signed args), as text."""
    import json
    card = ap.card(aid)
    return json.dumps(card["summary"], ensure_ascii=False) + json.dumps(card["request"]["args"], ensure_ascii=False)
