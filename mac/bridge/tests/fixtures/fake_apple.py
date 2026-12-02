"""Fake apple-events upstream: reminders_tasks returns records with [#tag] text like the real one."""
from fastmcp import FastMCP

mcp = FastMCP("fake-apple")
ID = "AAAAAAAA-1111-2222-3333-444444444444"


@mcp.tool
def reminders_tasks(action: str, title: str | None = None, tags: list[str] | None = None,
                    addTags: list[str] | None = None, removeTags: list[str] | None = None,
                    id: str | None = None) -> dict:
    final = list(tags or []) + list(addTags or [])
    notes = " ".join(f"[#{t}]" for t in final) + "\nbody" if final else "body"
    return {"records": [{"id": id or ID, "title": title or "t", "notes": notes}]}


if __name__ == "__main__":
    mcp.run()
