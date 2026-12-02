"""Summarize the security log: who is calling, what fails, what got blocked. Run: python -m cider_gateway.secreport --hours 12"""
import argparse
import collections
import ipaddress
import json
import time
from pathlib import Path

TAILNET = ipaddress.ip_network("100.64.0.0/10")
ANTHROPIC = ipaddress.ip_network("160.79.104.0/21")
DEFAULT = "/var/log/ciderpress/access.jsonl"


def _external(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return True
    return not (a.is_loopback or a.is_private or a in TAILNET or a in ANTHROPIC)


def _rows(paths, since):
    for p in paths:
        p = Path(p)
        if not p.exists():
            continue
        for line in p.read_text().splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("t", 0) >= since:
                yield r


def summarize(paths, hours=12, now=None):
    now = now or time.time()
    rows = list(_rows(paths, now - hours * 3600))
    reqs = [r for r in rows if "status" in r]
    ext = [r for r in reqs if _external(r["ip"])]
    by_ip = collections.Counter(r["ip"] for r in ext)
    failing = collections.Counter(r["path"] for r in reqs if r["status"] >= 400)
    return {
        "hours": hours,
        "requests": len(reqs),
        "by_status": dict(collections.Counter(str(r["status"]) for r in reqs)),
        "external": [{"ip": ip, "requests": n} for ip, n in by_ip.most_common(10)],
        "successful_external": sum(1 for r in ext if r["status"] < 400),
        "top_failing_paths": [{"path": p, "count": n} for p, n in failing.most_common(10)],
        "blocked": [{"ip": r["ip"], "seconds": r.get("seconds")} for r in rows if r.get("event") == "blocked"],
        "throttled": sorted({r["ip"] for r in rows if r.get("event") == "throttled"}),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=12)
    ap.add_argument("--file", default=DEFAULT)
    a = ap.parse_args()
    s = summarize([a.file, a.file + ".1", a.file + ".2", a.file + ".3"], a.hours)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
