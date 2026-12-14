"""Loopback transport smoke test using the official SDK on both sides."""

import asyncio
import socket
import httpx
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from Tests.MCP.test_bridge import Client


def test_official_sdk(home):
    c = Client()
    c.auth()

    async def run():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{sock.getsockname()[1]}/mcp"
            server = uvicorn.Server(
                uvicorn.Config(
                    c.app,
                    host="127.0.0.1",
                    access_log=False,
                    log_level="critical",
                    proxy_headers=False,
                )
            )
            proc = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                for _ in range(100):
                    if server.started:
                        break
                    await asyncio.sleep(0.05)
                assert server.started
                async with httpx.AsyncClient(
                    trust_env=False,
                    headers={"Authorization": c.http.headers["authorization"]},
                ) as http:
                    async with streamable_http_client(url, http_client=http) as (
                        r,
                        w,
                        _,
                    ):
                        async with ClientSession(r, w) as session:
                            assert (
                                await session.initialize()
                            ).serverInfo.name == "study-room"
                            tools = await session.list_tools()
                            assert len(tools.tools) == 38
                            resources = await session.list_resources()
                            widget = await session.read_resource(
                                resources.resources[0].uri
                            )
                            assert (
                                widget.contents[0].mimeType
                                == "text/html;profile=mcp-app"
                            )
                            assert "window.openai" in widget.contents[0].text
                            result = await session.call_tool("list_tasks", {})
                            assert result.structuredContent == {"items": []}
            finally:
                server.should_exit = True
                await proc

    asyncio.run(run())
