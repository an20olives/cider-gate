from fastmcp import FastMCP

mcp = FastMCP("fake-mail")


@mcp.tool(name="search-messages")
def search_messages(query: str = "") -> str:
    return f"found:{query}"


@mcp.tool(name="send-email")
def send_email(to: list[str], subject: str, body: str) -> str:
    return f"SENT to {to}"


if __name__ == "__main__":
    mcp.run()
