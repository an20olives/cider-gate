import sys

from fastmcp import FastMCP

mcp = FastMCP("fake-mail")
LOG = sys.argv[1] if len(sys.argv) > 1 else None


def _log(line: str) -> str:
    if LOG:
        with open(LOG, "a") as f:
            f.write(line + "\n")
    return line


@mcp.tool(name="search-messages")
def search_messages(query: str = "") -> str:
    return f"found:{query}"


@mcp.tool(name="send-email")
def send_email(to: list[str], subject: str, body: str) -> str:
    return _log(f"SENT to {to}")


@mcp.tool(name="reply-to-message")
def reply(id: str, body: str, send: bool = True) -> str:
    return _log(f"REPLY send={send}")


@mcp.tool(name="forward-message")
def forward(id: str, to: list[str]) -> str:
    return _log(f"FORWARD {to}")


@mcp.tool(name="send-saved-draft")
def send_saved_draft(id: str) -> str:
    return _log("SENDDRAFT")


@mcp.tool(name="send-serial-email")
def send_serial(rows: list[dict]) -> str:
    return _log("SERIAL")


@mcp.tool(name="create-rule")
def create_rule(name: str) -> str:
    return _log("RULE")


@mcp.tool(name="enable-rule")
def enable_rule(name: str) -> str:
    return _log("ENABLERULE")


@mcp.tool(name="create-draft")
def create_draft(to: list[str], subject: str, body: str) -> str:
    return _log("DRAFT")


if __name__ == "__main__":
    mcp.run()
