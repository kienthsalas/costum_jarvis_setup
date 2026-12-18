"""MCP stdio server that exposes Jarvis's tools to Claude Code.

Claude Code starts this process; it relays each tool call to the running Jarvis
(tools/bridge.py) so safety checks and spoken confirmations happen inside Jarvis.
Needs JARVIS_BRIDGE_URL and JARVIS_BRIDGE_TOKEN in its environment.
"""
from __future__ import annotations

import json
import os
import urllib.request

import anyio
import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

URL = os.environ.get("JARVIS_BRIDGE_URL", "")
TOKEN = os.environ.get("JARVIS_BRIDGE_TOKEN", "")


def _request(path: str, payload: dict | None = None, timeout: float = 120) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(URL + path, data=data, method="POST" if data else "GET",
                                 headers={"X-Jarvis-Token": TOKEN, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


async def list_tools(ctx, params) -> types.ListToolsResult:
    data = await anyio.to_thread.run_sync(lambda: _request("/tools"))
    return types.ListToolsResult(tools=[
        types.Tool(name=t["name"], description=t["description"], input_schema=t["input_schema"])
        for t in data["tools"]
    ])


async def call_tool(ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
    payload = {"name": params.name, "arguments": params.arguments or {}}
    try:
        # Long timeout: high-risk tools wait for a spoken confirmation.
        data = await anyio.to_thread.run_sync(lambda: _request("/call", payload, timeout=180))
        text, is_error = data.get("result", ""), bool(data.get("is_error"))
    except Exception as e:
        text, is_error = f"Jarvis bridge error: {e}", True
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=is_error)


server = Server("jarvis", on_list_tools=list_tools, on_call_tool=call_tool)


async def main() -> None:
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    anyio.run(main)
