import json

from cider_gateway.secreport import summarize


def test_summary_flags_external_callers_and_ignores_tailnet_and_anthropic(tmp_path):
    p = tmp_path / "access.jsonl"
    now = 10_000.0
    lines = [
        {"t": now - 60, "ip": "91.148.245.81", "method": "GET", "path": "/.env", "status": 404, "ua": "x"},
        {"t": now - 50, "ip": "91.148.245.81", "method": "GET", "path": "/.ssh/id_rsa", "status": 404, "ua": "x"},
        {"t": now - 40, "ip": "160.79.106.18", "method": "POST", "path": "/mcp", "status": 200, "ua": "Claude"},
        {"t": now - 30, "ip": "100.64.0.9", "method": "POST", "path": "/mcp", "status": 200, "ua": "c"},
        {"t": now - 20, "ip": "91.148.245.81", "event": "blocked", "seconds": 600},
        {"t": now - 99999, "ip": "1.2.3.4", "method": "GET", "path": "/old", "status": 404, "ua": "x"},
    ]
    p.write_text("\n".join(json.dumps(l) for l in lines))
    s = summarize([p], hours=1, now=now)
    assert s["requests"] == 4 and s["external"][0]["ip"] == "91.148.245.81" and s["external"][0]["requests"] == 2
    assert [x["ip"] for x in s["blocked"]] == ["91.148.245.81"]
    assert s["by_status"] == {"404": 2, "200": 2}
    assert "/.env" in [x["path"] for x in s["top_failing_paths"]]
    assert s["successful_external"] == 0
