"""Keep the tool list available while the Mac is offline (FastMCP looks tools up on the Mac before any middleware runs)."""
import asyncio

import mcp.types
from fastmcp.server.proxy import ProxyTool, ProxyToolManager
from fastmcp.tools.tool_manager import ToolManager
from fastmcp.tools.tool_transform import TransformedTool

from .offline import looks_offline
from .policy import safe_name, tool_allowed

KEY = "__tools__"
LIST_TIMEOUT_S = 4  # well under client patience; the full MCP timeout is 12 s


def _no_schema(tool):
    """Queued/cached replies carry their own structure, so don't advertise (and validate against) the Mac's output schema."""
    return tool.model_copy(update={"output_schema": None}) if isinstance(tool, ProxyTool) else tool


def _expose(tools):
    """What clients see: allowlisted tools only, with underscore-safe names that forward to the real upstream name."""
    out = {}
    for key, tool in tools.items():
        name = safe_name(key)
        if not tool_allowed(name):
            continue
        tool = _no_schema(tool)
        out[name] = TransformedTool.from_tool(tool, name=name) if name != key else tool
    return out


class ResilientToolManager(ProxyToolManager):
    def __init__(self, store, **kwargs):
        super().__init__(**kwargs)
        self.store = store

    async def get_tools(self):
        # Listing tools is read-only, so any failure (including a Mac that accepts but never answers,
        # e.g. Tailscale stopped on the Mac) may fall back to the saved list. Writes keep the strict rule.
        try:
            tools = await asyncio.wait_for(super().get_tools(), LIST_TIMEOUT_S)
        except Exception as e:
            if self.store.cache_get(KEY) is None and not looks_offline(e):
                raise
            return await self._from_snapshot()
        snap = [t.to_mcp_tool().model_dump(mode="json", exclude_none=True)
                for t in tools.values() if isinstance(t, ProxyTool)]
        if snap:
            self.store.cache_put(KEY, snap, 0.0)
        return _expose(tools)

    async def _from_snapshot(self):
        tools = await ToolManager.get_tools(self)  # local tools only
        hit = self.store.cache_get(KEY)
        if hit is None:
            raise RuntimeError("Client failed to connect: Mac offline and no saved tool list yet")
        client = await self._get_client()
        for d in hit[0]:
            t = ProxyTool.from_mcp_tool(client, mcp.types.Tool.model_validate(d))
            tools.setdefault(t.name, t)
        return _expose(tools)


def install(proxy, store):
    old = proxy._tool_manager
    proxy._tool_manager = ResilientToolManager(store, client_factory=old.client_factory,
                                               transformations=getattr(old, "transformations", None))
    return proxy
