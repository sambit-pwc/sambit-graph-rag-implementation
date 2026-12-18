"""MCP client gateway used by the LangGraph agent.

MCP_TRANSPORT=inprocess (default): calls the same tool functions the servers register (no subprocess
hop; used for load tests).  MCP_TRANSPORT=stdio: speaks the real MCP protocol to the three server
processes (python -m src.mcp_servers.<name>) through the official `mcp` client SDK.
"""
from __future__ import annotations

import asyncio
import json
import sys
import threading
from concurrent.futures import TimeoutError as FuturesTimeout

from src.config import ROOT, SETTINGS

SERVERS = {"clinical-terminology": "src.mcp_servers.clinical_terminology",
           "azure-cosmos-graph": "src.mcp_servers.azure_cosmos_graph",
           "telemetry-store": "src.mcp_servers.telemetry_store"}


class MCPError(Exception):
    pass


def _inprocess_fn(server: str, tool: str):
    import importlib
    return getattr(importlib.import_module(SERVERS[server]), tool)


class _StdioClient:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.sessions: dict = {}
        self._stack = None
        threading.Thread(target=self.loop.run_forever, daemon=True, name="mcp-loop").start()

    async def _session(self, server: str):
        if server in self.sessions:
            return self.sessions[server]
        from contextlib import AsyncExitStack
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        if self._stack is None:
            self._stack = AsyncExitStack()
        params = StdioServerParameters(command=sys.executable, args=["-m", SERVERS[server]], cwd=str(ROOT))
        r, w = await self._stack.enter_async_context(stdio_client(params))
        sess = await self._stack.enter_async_context(ClientSession(r, w))
        await sess.initialize()
        self.sessions[server] = sess
        return sess

    async def _call(self, server, tool, args):
        sess = await self._session(server)
        res = await sess.call_tool(tool, args)
        if res.isError:
            raise MCPError(res.content[0].text if res.content else "tool error")
        text = res.content[0].text if res.content else "null"
        return json.loads(text)

    def call(self, server, tool, args, timeout):
        fut = asyncio.run_coroutine_threadsafe(self._call(server, tool, args), self.loop)
        try:
            return fut.result(timeout)
        except FuturesTimeout as ex:
            fut.cancel()
            raise MCPError(f"timeout calling {server}.{tool}") from ex


class MCPGateway:
    def __init__(self, transport: str | None = None, timeout_s: float = 10.0):
        self.transport = transport or SETTINGS.mcp_transport
        self.timeout_s = timeout_s
        self._stdio = _StdioClient() if self.transport == "stdio" else None
        self.calls = 0

    def call(self, server: str, tool: str, **args):
        self.calls += 1
        if self._stdio:
            return self._stdio.call(server, tool, args, self.timeout_s)
        try:
            return _inprocess_fn(server, tool)(**args)
        except Exception as ex:
            raise MCPError(f"{server}.{tool}: {ex}") from ex
