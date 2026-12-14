"""Streamable HTTP, exposed separately from the local study application."""

import asyncio
import base64
import json
import logging
import time
from collections import deque
from contextlib import asynccontextmanager

import uvicorn
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from pathlib import Path
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.applications import Starlette
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from Backend.store import dump, init, path, tx
from StudyMCP.auth import load, audit_call
from StudyMCP.schemas import TOOLS, WIDGET_URI
from StudyMCP.tools import execute, file_bytes
from Workers.queue import service


def create_app(policy=None):
    server = Server("study-room")
    manager = StreamableHTTPSessionManager(
        app=server, stateless=True, json_response=True, max_request_body_size=256 * 1024
    )
    rate = deque()

    def challenge(code, scopes):
        return f'Bearer resource_metadata="{policy.metadata}", error="{code}", scope="{" ".join(scopes)}"'

    mime = "text/html;profile=mcp-app"

    @server.list_resources()
    async def resources():
        return [types.Resource(uri=WIDGET_URI, name="研习室文件传输", mimeType=mime)]

    @server.read_resource()
    async def read_resource(uri):
        if str(uri) != WIDGET_URI:
            raise ValueError("未知组件")
        return [
            ReadResourceContents(
                content=Path(__file__)
                .with_name("transfer.html")
                .read_text(encoding="utf8"),
                mime_type=mime,
                meta={
                    "ui": {
                        "prefersBorder": True,
                        "csp": {"connectDomains": [], "resourceDomains": []},
                    },
                    "openai/widgetDescription": "在研习室选择资料、确认交卷或校验并保存文件。",
                },
            )
        ]

    @server.list_tools()
    async def definitions():
        return [types.Tool(**item) for item in TOOLS.values()]

    @server.call_tool(validate_input=False)
    async def call(name, arguments):
        spec = TOOLS.get(name)
        user = None
        summary = ""
        extra = {}
        code = "INVALID_REQUEST"
        try:
            if not spec:
                raise ValueError()
            required = spec["securitySchemes"][0]["scopes"]
            if name == "open_study_uploader" and arguments.get("exam_id"):
                required = [*required, "grading:create"]
            header = server.request_context.request.headers.get("authorization", "")
            await asyncio.to_thread(policy.verify, header, required)
            user = policy.subject
            summary = ",".join(
                sorted(arguments.keys() & spec["inputSchema"]["properties"].keys())
            )
            out, blob = await asyncio.to_thread(execute, name, arguments, policy)
            blocks = [types.TextContent(type="text", text=dump(out))]
            if name == "read_artifact_chunk":
                extra["studyChunk"] = base64.b64encode(blob).decode()
            elif blob:
                resource = types.BlobResourceContents(
                    uri="study://artifact/" + out["artifact_id"],
                    mimeType=out["mime_type"],
                    blob=base64.b64encode(blob).decode(),
                )
                blocks.append(
                    types.EmbeddedResource(type="resource", resource=resource)
                )
            await asyncio.to_thread(
                audit_call,
                name,
                out.get("status", "ok"),
                summary,
                out.get("job_id"),
                user,
            )
            return types.CallToolResult(
                content=blocks, structuredContent=out, _meta=extra or None
            )
        except PermissionError as e:
            code = (
                str(e)
                if str(e) in ("invalid_token", "insufficient_scope")
                else "access_denied"
            )
            extra = {"mcp/www_authenticate": [challenge(code, required)]}
        except Exception as e:
            if str(e) in ("闭卷", "未解锁"):
                code = "EXAM_LOCKED"
            elif str(e) == "未找到对应记录" or isinstance(e, StopIteration):
                code = "NOT_FOUND"
            elif str(e) == "请先确认已学知识范围":
                code = "NO_LEARNED_SCOPE"
            elif str(e) == "月末冲突":
                code = "SCHEDULE_CONFLICT"
        await asyncio.to_thread(
            audit_call, name if spec else "unknown", code, summary, None, user
        )
        return types.CallToolResult(
            isError=True,
            content=[
                types.TextContent(type="text", text=dump({"error": {"code": code}}))
            ],
            _meta=extra,
        )

    class Transport:
        async def __call__(self, scope, receive, send):
            await manager.handle_request(scope, receive, send)

    async def metadata(request):
        if not policy:
            return JSONResponse({"error": "not_configured"}, 503)
        return JSONResponse(
            {
                "resource": policy.resource,
                "authorization_servers": [policy.issuer],
                "scopes_supported": policy.scopes,
                "bearer_methods_supported": ["header"],
            }
        )

    async def artifact(request):
        if not policy or not policy.public_download:
            return Response(status_code=404)
        try:
            policy.verify(request.headers.get("authorization", ""), ["artifacts:read"])
            aid = request.path_params["aid"]
            with tx(False) as c:
                data, mime = file_bytes(c, aid)
            audit_call("download", "ok", principal=policy.subject)
            return Response(
                data,
                media_type=mime,
                headers={
                    "Content-Disposition": 'attachment; filename="'
                    + aid
                    + {
                        "application/pdf": ".pdf",
                        "text/plain": ".txt",
                        "application/json": ".json",
                    }[mime]
                    + '"',
                    "Cache-Control": "no-store",
                    "X-Content-Type-Options": "nosniff",
                },
            )
        except PermissionError as exc:
            audit_call("download", "denied")
            return Response(
                status_code=401,
                headers={"WWW-Authenticate": challenge(str(exc), ["artifacts:read"])},
            )
        except Exception:
            audit_call("download", "denied")
            return Response(status_code=404)

    @asynccontextmanager
    async def lifespan(app):
        init()

        async def beat():
            while True:
                with tx() as c:
                    service(c, "mcp", {"configured": bool(policy)})
                await asyncio.sleep(5)

        timer = asyncio.create_task(beat())
        try:
            async with manager.run():
                yield
        finally:
            timer.cancel()
            with tx() as c:
                c.execute("delete from services where name='mcp'")

    app = Starlette(
        routes=[
            Route("/mcp", Transport(), methods=["POST", "GET", "DELETE"]),
            Route("/.well-known/oauth-protected-resource/mcp", metadata),
            Route("/.well-known/oauth-protected-resource", metadata),
            Route("/artifacts/{aid}", artifact),
        ],
        lifespan=lifespan,
    )
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )
    from starlette.middleware.base import BaseHTTPMiddleware

    async def gate(req, next):
        if req.headers.get("origin") not in (None, "https://chatgpt.com"):
            return Response(status_code=403)
        now = time.monotonic()
        while rate and rate[0] < now - 60:
            rate.popleft()
        if len(rate) >= 120:
            return Response(status_code=429)
        rate.append(now)
        if req.url.path == "/mcp":
            if not policy:
                return JSONResponse({"error": "not_configured"}, 503)
            # Tool discovery contains no private data. Require auth for all other messages.
            public = False
            if req.method == "POST":
                buf = bytearray()
                async for chunk in req.stream():
                    buf.extend(chunk)
                    if len(buf) > 256 * 1024:
                        return Response(status_code=413)
                req._body = bytes(buf)
                try:
                    msg = json.loads(buf)
                    public = isinstance(msg, dict) and msg.get("method") in (
                        "initialize",
                        "notifications/initialized",
                        "tools/list",
                        "resources/list",
                        "resources/templates/list",
                        "resources/read",
                        "ping",
                    )
                except Exception:
                    return Response(status_code=400)
            if not public:
                try:
                    await asyncio.to_thread(
                        policy.verify, req.headers.get("authorization", ""), []
                    )
                except PermissionError:
                    await asyncio.to_thread(audit_call, "mcp", "invalid_token")
                    return Response(
                        status_code=401,
                        headers={
                            "WWW-Authenticate": challenge(
                                "invalid_token", policy.scopes
                            )
                        },
                    )
        r = await next(req)
        r.headers["Cache-Control"] = "no-store"
        return r

    app.add_middleware(BaseHTTPMiddleware, dispatch=gate)
    return app


async def serve():
    try:
        policy = load()
    except Exception:
        raise SystemExit("请检查 Config/mcp.json 公钥及资源策略") from None
    if not policy:
        print("尚未配置 OAuth，所有学习调用均被禁用。")
    logging.getLogger("mcp").setLevel(logging.CRITICAL)
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(policy),
            host="127.0.0.1",
            port=8767,
            access_log=False,
            proxy_headers=False,
        )
    )
    stop = path("Database/mcp.stop")
    stop.unlink(missing_ok=True)

    async def watch():
        while not stop.exists():
            await asyncio.sleep(0.5)
        server.should_exit = True

    watcher = asyncio.create_task(watch())
    try:
        await server.serve()
    finally:
        watcher.cancel()


if __name__ == "__main__":
    asyncio.run(serve())
