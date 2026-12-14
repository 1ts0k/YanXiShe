import asyncio
import base64
import contextlib
import re
import secrets
import socket
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from starlette.testclient import TestClient

from Scripts import trial as launcher
from StudyMCP.server import create_app
from StudyMCP.trial_oauth import Trial, digest

ISSUER = "https://trial.example"
RESOURCE = "https://resource.example/mcp"
CALLBACK = "https://chatgpt.com/connector/oauth/synthetic-demo"


@pytest.fixture
def trial(home):
    service = Trial(ISSUER, RESOURCE, CALLBACK)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(digest(verifier)).decode().rstrip("=")
    params = {
        "client_id": service.client,
        "response_type": "code",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": "state-000",
        "resource": RESOURCE,
        "redirect_uri": CALLBACK,
        "scope": "jobs:read",
    }
    with TestClient(service.app(), base_url=ISSUER, follow_redirects=False) as http:
        yield service, http, params, verifier


def begin(http, params):
    page = http.get("/authorize", params=params)
    assert page.status_code == 200
    assert "no-store" in page.headers["cache-control"]
    return re.search(r"<strong>([0-9A-F]{10})</strong>", page.text)[1]


def grant(trial):
    service, http, params, verifier = trial
    number = begin(http, params)
    payload = {"data": {"request": number}, "headers": {"Origin": ISSUER}}
    assert http.post("/continue", **payload).status_code == 403
    assert http.post("/approve", data={"request": number}).status_code == 404
    assert http.post("/continue", data={"request": number}).status_code == 400
    with pytest.raises(ValueError):
        service.approve(number, ["sources:upload"])
    service.approve(number, ["jobs:read"])
    with TestClient(service.app(), base_url=ISSUER) as other:
        assert other.post("/continue", **payload).status_code == 400
    response = http.post("/continue", **payload)
    assert response.status_code == 303
    assert http.post("/continue", **payload).status_code == 400
    location = response.headers["location"]
    assert location.split("?")[0] == CALLBACK
    parts = parse_qs(urlsplit(location).query)
    assert parts["iss"] == [ISSUER] and parts["state"] == [params["state"]]
    return {
        "grant_type": "authorization_code",
        "code_verifier": verifier,
        "code": parts["code"][0],
        "resource": RESOURCE,
        "redirect_uri": CALLBACK,
        "client_id": service.client,
    }


def test_pair_and_query(trial):
    service, http, _, _ = trial
    assert (
        http.get("/.well-known/oauth-authorization-server").json()["issuer"] == ISSUER
    )
    assert http.get("/jwks").json() == service.policy.jwks
    for path in ("/mcp", "/api/state", "/jobs", "/artifacts", "/config", "/"):
        assert http.get(path).status_code == 404
    form = grant(trial)
    res = http.post("/token", data=form)
    assert res.status_code == 200
    assert http.post("/token", data=form).status_code == 400
    bearer = "Bearer " + res.json()["access_token"]
    with pytest.raises(PermissionError):
        service.policy.verify(bearer, ["sources:upload"])
    with TestClient(
        create_app(service.policy),
        headers={
            "Authorization": bearer,
            "Accept": "application/json, text/event-stream",
        },
    ) as mcp:
        result = mcp.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "method": "tools/call",
                "id": 1,
                "params": {"name": "list_tasks", "arguments": {}},
            },
        )
        assert result.json()["result"]["structuredContent"] == {"items": []}
    with pytest.raises(PermissionError):
        Trial(ISSUER, RESOURCE, CALLBACK).policy.verify(bearer, ["jobs:read"])


def test_pair_limits(trial):
    service, http, params, _ = trial
    for invalid in (
        {"redirect_uri": CALLBACK + "/bad"},
        {"client_id": "other"},
        {"scope": "jobs:cancel"},
        {"resource": RESOURCE + "/bad"},
        {"code_challenge_method": "plain"},
        {"code_challenge": "x"},
    ):
        assert http.get("/authorize", params=params | invalid).status_code == 400
    assert (
        http.get("/authorize", params=[*params.items(), ("client_id", "x")]).status_code
        == 400
    )
    number = begin(http, params)
    service.pending[number]["end"] = 0
    with pytest.raises(ValueError):
        service.approve(number, ["jobs:read"])
    form = grant(trial)
    for invalid in (
        {"resource": RESOURCE + "/bad"},
        {"redirect_uri": CALLBACK + "/bad"},
        {"client_id": "wrong"},
        {"code_verifier": "a" * 64},
    ):
        assert http.post("/token", data=form | invalid).status_code == 400
    assert http.post("/token", data=form).status_code == 400
    form = grant(trial)
    service.codes[digest(form["code"])]["end"] = 0
    assert http.post("/token", data=form).status_code == 400


@pytest.mark.parametrize("stop_before_key", [False, True])
def test_isolated_launch(home, monkeypatch, stop_before_key):
    tid = "tunnel_" + "a" * 32
    resource = "https://api.openai.com/v1/mcp/" + tid
    assert launcher.validate_resource(resource, tid) == resource
    for wrong in (
        resource + "x",
        resource.replace("api.openai.com", "evil.example"),
        resource + "?url=s",
    ):
        with pytest.raises(ValueError):
            launcher.validate_resource(wrong, tid)
    for port in (8765, 8767, 8768):
        with pytest.raises(ValueError):
            launcher.relay_args("test", port)
    calls = []

    async def run():
        with socket.socket() as auth, socket.socket() as mcp:
            auth.bind(("127.0.0.1", 0))
            mcp.bind(("127.0.0.1", 0))
            auth_addr = f"http://127.0.0.1:{auth.getsockname()[1]}"
            mcp_addr = f"http://127.0.0.1:{mcp.getsockname()[1]}"

            def check_test_port(policy):
                with httpx.Client(base_url=mcp_addr, trust_env=False) as client:
                    assert launcher.tunnel.probe(client, policy).startswith(
                        "本机发现通过"
                    )

            monkeypatch.setattr(launcher.tunnel, "check_service", check_test_port)

            @contextlib.asynccontextmanager
            async def relay(exe, port):
                assert launcher.relay_args(exe, port)[-1] == auth_addr
                proc = asyncio.Event()
                proc.returncode = None
                yield ISSUER, proc
                calls.append("relay stopped")

            async def verify(service, proc):
                async with httpx.AsyncClient(
                    base_url=auth_addr,
                    headers={"Host": "trial.example"},
                    trust_env=False,
                ) as http:
                    assert (await http.get("/jwks")).json() == service.policy.jwks
                    assert (await http.get("/mcp")).status_code == 404
                    assert (await http.get("/api/state")).status_code == 404
                    assert (
                        await http.get(
                            mcp_addr + "/authorize", headers={"Host": "127.0.0.1"}
                        )
                    ).status_code == 404
                calls.append("isolated")
                if stop_before_key:
                    proc.set()

            async def prompt():
                assert calls == ["isolated"]
                if stop_before_key:
                    await asyncio.Event().wait()
                return "sk-synthetic"

            async def mock_connect(args, folder, env):
                assert env["CONTROL_PLANE_API_KEY"] == "sk-synthetic"
                assert all("synthetic" not in arg for arg in args)
                try:
                    await asyncio.Event().wait()
                finally:
                    calls.append("client stopped")

            inputs = iter([resource, "q"])

            async def mock_input(prompt):
                return next(inputs)

            monkeypatch.setattr(launcher, "relay", relay)
            monkeypatch.setattr(launcher, "wait_for_metadata", verify)
            monkeypatch.setattr(launcher.tunnel, "connect", mock_connect)
            monkeypatch.setattr(launcher, "console_line", mock_input)
            if stop_before_key:
                with pytest.raises(launcher.tunnel.LaunchError):
                    await launcher.run_trial("test", tid, CALLBACK, prompt, mcp, auth)
                assert not (home / "Config/mcp.json").exists()
                return
            await launcher.run_trial("test", tid, CALLBACK, prompt, mcp, auth)
            cfg = (home / "Config/mcp.json").read_text()
            assert resource in cfg and "synthetic" not in cfg

    asyncio.run(asyncio.wait_for(run(), 12))
    if stop_before_key:
        assert calls == ["isolated"]
    else:
        assert calls == ["isolated", "client stopped", "relay stopped"]


def test_provisioning_messages():
    async def read(line):
        reader = asyncio.StreamReader()
        reader.feed_data(line)
        reader.feed_eof()
        return await launcher.address(reader)

    assert (
        asyncio.run(read(b"INF | https://example-test.trycloudflare.com |\n"))
        == "https://example-test.trycloudflare.com"
    )
    with pytest.raises(launcher.tunnel.LaunchError, match="限流"):
        asyncio.run(read(b"status 429: ignored\n"))
    with pytest.raises(launcher.tunnel.LaunchError):
        asyncio.run(read(b"INF | https://example.trycloudflare.com.evil.test |\n"))
