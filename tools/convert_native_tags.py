"""One-off: set NATIVE tags on every reminder tagged todoist-import, using its text tags. Does not touch notes."""
import asyncio, json, os, subprocess, sys
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

async def main():
    tok = subprocess.run(["security", "find-generic-password", "-s", "cider-press", "-a", "bridge-token", "-w"],
                         capture_output=True, text=True).stdout.strip()
    t = StreamableHttpTransport(os.environ["CIDER_BRIDGE_URL"], headers={"Authorization": f"Bearer {tok}"})
    ok = fail = 0
    async with Client(t, timeout=180) as c:
        r = await c.call_tool("reminders_tasks", {"action": "read", "filterTags": ["todoist-import"], "showCompleted": True})
        recs = r.structured_content["records"]
        print(f"{len(recs)} reminders", flush=True)
        only = os.environ.get("ONLY")
        for x in recs:
            if only and not any(k in x["title"] for k in only.split("|")): continue
            tags = x.get("tags") or []
            if not tags:
                print("SKIP no text tags:", x["title"][:50], flush=True); continue
            try:
                res = await c.call_tool("reminders_native_tags", {"id": x["id"], "tags": tags}, raise_on_error=False)
                if res.is_error: raise RuntimeError(str(res.content[0].text)[:150])
                ok += 1; print("ok  ", ",".join(tags), "|", x["title"][:45], flush=True)
            except Exception as e:
                fail += 1; print("FAIL", x["title"][:45], str(e)[:150], flush=True)
    print(f"done ok={ok} fail={fail}", flush=True)
asyncio.run(main())
