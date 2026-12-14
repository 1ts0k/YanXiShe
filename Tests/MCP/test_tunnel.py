"""Use synthetic public keys and loopback only. No account or real tunnel."""

import asyncio
import json
import os
import socket
import subprocess
from urllib.parse import urlsplit

import pytest
import uvicorn
from starlette.responses import JSONResponse, Response

from Scripts import configure_oauth as setup
from Scripts import tunnel
from StudyMCP.auth import Policy, load
from StudyMCP.preflight import BINARY, URL, verify_binary
from StudyMCP.server import create_app
from Tests.MCP.test_bridge import Client

ID = "tunnel_" + "0" * 32
AUD = "https://resource.example/mcp"


@pytest.fixture
def oauth(home, monkeypatch):
    p = Client().policy
    meta = {
        "issuer": p.issuer,
        "authorization_endpoint": p.issuer + "/auth",
        "token_endpoint": p.issuer + "/token",
        "jwks_uri": p.issuer + "/keys",
        "code_challenge_methods_supported": ["S256"],
        "response_types_supported": ["code"],
        "scopes_supported": setup.CORE,
    }

    def fake(url, hosts, *, limit):
        assert hosts == ["issuer.example"] and limit == 524288
        assert url in (
            p.issuer + "/.well-known/oauth-authorization-server",
            p.issuer + "/keys",
        )
        return json.dumps(p.jwks if url.endswith("/keys") else meta)

    monkeypatch.setattr(setup, "download", fake)
    return p, meta


def test_oauth_setup(oauth, monkeypatch, home):
    p, _meta = oauth
    setup.create(p.issuer, AUD, p.subject, setup.READ)
    policy = load()
    assert policy.scopes == setup.READ and not policy.public_download
    assert policy.jwks["keys"][0].keys() == {"kty", "kid", "e", "n"}
    with pytest.raises(ValueError):
        setup.create(p.issuer, AUD, "other", setup.CORE)
    assert load() == policy
    for bad in ("tunnel_", ID + " --mcp.command=x", "X" * 32, ID + "\n"):
        with pytest.raises(ValueError):
            tunnel.flags(bad, policy)
    with pytest.raises(ValueError):
        tunnel.flags(ID, p)
    args = tunnel.flags("tunnel_us12_" + "a" * 32, policy)
    assert "--mcp.server-url=http://127.0.0.1:8767/mcp" in args
    for name in (
        "CONTROL_PLANE_BASE_URL",
        "OPENAI_API_KEY",
        "MCP_COMMAND",
        "TUNNEL_CLIENT_PROFILE",
        "ADMIN_UI_ENABLED",
        "HTTP_PROXY",
    ):
        monkeypatch.setenv(name, "untrusted")
    assert "untrusted" not in tunnel.isolated_env(home).values()


@pytest.mark.parametrize(
    "changes",
    [
        {"jwks_uri": "https://other.example/keys"},
        {"issuer": "https://other.example"},
        {"code_challenge_methods_supported": ["plain"]},
        {"scopes_supported": ["study:read"]},
        {"token_endpoint": "https://user:pass@issuer.example/token"},
        {"authorization_endpoint": "https://issuer.example/auth?key=test"},
    ],
)
def test_bad_discovery(oauth, changes):
    p, meta = oauth
    meta.update(changes)
    with pytest.raises(ValueError):
        setup.create(p.issuer, AUD, p.subject, setup.CORE)
    assert load() is None


def test_bad_keys_and_audience(oauth):
    p, _meta = oauth
    key = p.jwks["keys"][0]
    key["p"] = "private"
    with pytest.raises(ValueError):
        setup.create(p.issuer, AUD, p.subject, setup.READ)
    del key["p"]
    for aud in (
        "http://example.org",
        "https://",
        "https://url.example/#x",
        "https://name:pw@example.org",
    ):
        with pytest.raises(ValueError):
            setup.create(p.issuer, aud, p.subject, setup.READ)
    p.jwks["keys"].append(key)
    with pytest.raises(ValueError):
        Policy.model_validate(p.model_dump())
    assert load() is None


def test_joint_launcher(home, monkeypatch, oauth):
    p, _ = oauth
    setup.create(p.issuer, AUD, p.subject, setup.READ)
    policy = load()
    calls = []

    async def simulated_connect(args, folder, env):
        assert env["CONTROL_PLANE_API_KEY"] == "synthetic-placeholder"
        assert all("synthetic-placeholder" not in arg for arg in args)
        calls.append("started")
        try:
            (home / "Database/mcp.stop").touch()
            await asyncio.Event().wait()
        finally:
            calls.append("stopped")

    monkeypatch.setattr(tunnel, "connect", simulated_connect)
    monkeypatch.setattr(tunnel, "getpass", lambda prompt: "synthetic-placeholder")
    args = tunnel.flags(ID, policy)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        monkeypatch.setattr(tunnel, "URL", f"http://127.0.0.1:{sock.getsockname()[1]}")
        asyncio.run(asyncio.wait_for(tunnel.launch(sock, policy, args), 12))
    assert calls == ["started", "stopped"]


@pytest.mark.skipif(
    os.name != "nt" or not BINARY.exists(), reason="project Windows client required"
)
def test_official_tunnel_doctor(home, oauth, capsys):
    verify_binary()
    p, _ = oauth
    setup.create(p.issuer, AUD, p.subject, setup.CORE)
    policy = load()

    # Only the test server has this local metadata provider. Never weaken Policy.
    async def run():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            base = f"http://127.0.0.1:{sock.getsockname()[1]}"
            app = create_app(
                policy.model_copy(update={"issuer": base, "resource": base + "/mcp"})
            )

            async def provider(request):
                return JSONResponse(
                    {
                        "issuer": base,
                        "authorization_endpoint": base + "/auth",
                        "token_endpoint": base + "/token",
                        "registration_endpoint": base + "/register",
                        "response_types_supported": ["code"],
                        "code_challenge_methods_supported": ["S256"],
                    }
                )

            app.add_route("/.well-known/oauth-authorization-server", provider)
            polled = asyncio.Event()

            async def no_work(request):
                if "poll" in request.url.path:
                    polled.set()
                await asyncio.sleep(0.25)
                return Response(status_code=204)

            app.add_route("/v1/{rest:path}", no_work, methods=["POST", "GET"])
            server = uvicorn.Server(
                uvicorn.Config(
                    app, access_log=False, log_level="critical", proxy_headers=False
                )
            )
            task = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                while not server.started:
                    assert not task.done()
                    await asyncio.sleep(0.05)
                flags = [
                    x.replace(URL, base).replace(p.issuer, base)
                    for x in tunnel.flags(ID, policy)
                ]
                env = tunnel.isolated_env(home) | {
                    "CONTROL_PLANE_API_KEY": "offline-placeholder"
                }
                result = await asyncio.to_thread(
                    subprocess.run,
                    [
                        str(BINARY),
                        "doctor",
                        "--json",
                        "--control-plane.base-url=http://127.0.0.1:1",
                        *flags,
                    ],
                    cwd=home,
                    env=env,
                    capture_output=True,
                    timeout=20,
                )
                checks = json.loads(result.stdout)["checks"]
                failed = [
                    (x["id"], x["summary"]) for x in checks if x["status"] == "FAIL"
                ]
                assert result.returncode == 0, failed
                assert {
                    "mcp_server_reachable",
                    "oauth_metadata",
                    "health_listener",
                } <= {x["id"] for x in checks if x["status"] == "PASS"}
                runtime = asyncio.create_task(
                    tunnel.connect(
                        ["--control-plane.base-url=" + base, *flags], home, env
                    )
                )
                try:
                    for _ in range(100):
                        if runtime.done():
                            await runtime
                            pytest.fail("unexpected exit")
                        if polled.is_set() and (home / "health.url").is_file():
                            break
                        await asyncio.sleep(0.1)
                    assert polled.is_set()
                    assert (
                        (home / "health.url")
                        .read_text()
                        .startswith("http://127.0.0.1:")
                    )
                    await asyncio.sleep(2.2)
                    assert not runtime.done()
                    assert "隧道就绪，请在 ChatGPT" in capsys.readouterr().out
                    port = urlsplit((home / "health.url").read_text().strip()).port
                finally:
                    runtime.cancel()
                    await asyncio.gather(runtime, return_exceptions=True)
                with socket.socket() as health:
                    health.settimeout(0.5)
                    assert health.connect_ex(("127.0.0.1", port)) != 0
            finally:
                server.should_exit = True
                await task

    asyncio.run(run())
