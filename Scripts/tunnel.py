"""Foreground Windows launcher for one local study server and one verified client."""

import asyncio
import json
import logging
import os
import re
import socket
import subprocess
import sys
import tempfile
from getpass import getpass
from pathlib import Path

import httpx
import uvicorn

from Backend.store import path, root
from StudyMCP.auth import https_origin, load
from StudyMCP.preflight import BINARY, URL, probe, verify_binary
from StudyMCP.server import create_app


class LaunchError(ValueError):
    """Only locally defined messages can reach the console."""


def check(ok, message):
    if not ok:
        raise LaunchError(message)


def flags(tunnel_id, policy):
    check(
        re.fullmatch(r"tunnel_(?:[a-z0-9]{4}_)?[a-z0-9]{32}", tunnel_id),
        "隧道 ID 格式无效",
    )
    check(
        policy and policy.resource == URL + "/mcp" and not policy.public_download,
        "请先配置隧道专用 OAuth 策略",
    )
    return [
        "--control-plane.tunnel-id=" + tunnel_id,
        "--mcp.server-url=" + URL + "/mcp",
        "--mcp.oauth-trusted-origin=" + https_origin(policy.issuer),
        "--health.listen-addr=127.0.0.1:0",
        "--log.format=json",
        "--log.level=warn",
    ]


def isolated_env(folder):
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    for k in (
        "TEMP",
        "TMP",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "HOME",
        "XDG_CONFIG_HOME",
    ):
        env[k] = str(folder)
    return env


def check_service(policy):
    with httpx.Client(
        base_url=URL, timeout=4, follow_redirects=False, trust_env=False
    ) as http:
        check(probe(http, policy).startswith("本机发现通过"), "本机探测失败")


async def child(args, folder, env, *, capture=False):
    return await asyncio.create_subprocess_exec(
        str(BINARY),
        *args,
        cwd=folder,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


async def close_process(proc):
    if proc and proc.returncode is None:
        try:
            proc.terminate()
        except ProcessLookupError:
            pass
        await proc.wait()


async def connect(args, folder, env):
    proc = await child(["doctor", "--json", *args], folder, env, capture=True)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=60)
        checks = {item["id"]: item["status"] for item in json.loads(out)["checks"]}
        for key, label in (
            ("mcp_server_reachable", "MCP 初始化"),
            ("oauth_metadata", "OAuth 发现"),
            ("health_listener", "健康检查端口"),
        ):
            check(checks.get(key) == "PASS", label + "未通过")
        check(proc.returncode == 0, "官方客户端诊断失败")
    finally:
        await close_process(proc)
    health = Path(folder) / "health.url"
    proc = await child(["run", *args, "--health.url-file=" + str(health)], folder, env)
    try:
        async with httpx.AsyncClient(
            trust_env=False, timeout=2, follow_redirects=False
        ) as http:
            previous = None
            failures = 0
            while True:
                check(proc.returncode is None, "隧道已退出，请检查运行密钥、权限及网络")
                ready = False
                if health.is_file():
                    base = health.read_text(encoding="utf8").strip().rstrip("/")
                    check(
                        re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", base),
                        "健康检查地址无效",
                    )
                    try:
                        ready = (await http.get(base + "/readyz")).status_code == 200
                    except httpx.HTTPError:
                        pass
                if previous != ready:
                    print(
                        "隧道就绪，请在 ChatGPT 插件中连接并验证。"
                        if ready
                        else "等待隧道就绪…",
                        flush=True,
                    )
                previous = ready
                failures = 0 if ready else failures + 1
                if failures >= 60:
                    raise LaunchError("隧道未就绪，请检查账号权限和网络")
                await asyncio.sleep(2)
    finally:
        await close_process(proc)


async def launch(sock, policy, args):
    logging.getLogger("mcp").setLevel(logging.CRITICAL)
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(policy),
            access_log=False,
            proxy_headers=False,
            log_level="warning",
        )
    )
    stop = path("Database/mcp.stop")
    stop.unlink(missing_ok=True)
    local = asyncio.create_task(server.serve(sockets=[sock]))
    tunnel = None
    with tempfile.TemporaryDirectory(prefix="study-tunnel-") as folder:
        env = isolated_env(folder)
        try:
            while not server.started:
                check(not local.done(), "MCP 启动失败")
                await asyncio.sleep(0.1)
            await asyncio.to_thread(check_service, policy)
            check(not stop.exists() and not server.should_exit, "已取消")
            print(
                "本机检查通过。仅输入具有 Tunnels Read + Use 的运行密钥，不使用管理员密钥。"
            )
            key = getpass("运行密钥（隐藏输入，回车取消）> ").strip()
            check(
                key
                and not key.startswith("sk-admin-")
                and not stop.exists()
                and not server.should_exit,
                "已取消或密钥类型错误",
            )
            env["CONTROL_PLANE_API_KEY"] = key
            del key
            tunnel = asyncio.create_task(connect(args, folder, env))
            while not local.done() and not stop.exists() and not server.should_exit:
                if tunnel.done():
                    await tunnel
                    break
                await asyncio.sleep(0.25)
        finally:
            if tunnel is not None:
                tunnel.cancel()
                await asyncio.gather(tunnel, return_exceptions=True)
            env.clear()
            server.should_exit = True
            await local


def main():
    check(
        os.name == "nt" and sys.stdin.isatty() and sys.stdout.isatty(),
        "请在本机 Windows 控制台运行",
    )
    try:
        verify_binary()
    except (ValueError, OSError):
        raise LaunchError("官方客户端未安装或文件校验失败。") from None
    policy = load()
    check(policy, "请先配置 OAuth")
    print("数据根", root())
    print("仅连接 127.0.0.1:8767/mcp。关闭前按 Ctrl+C，不会启动 Worker。")
    args = flags(input("Platform 隧道 ID > ").strip(), policy)
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("127.0.0.1", 8767))
        asyncio.run(launch(sock, policy, args))


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("已退出")
    except LaunchError as exc:
        raise SystemExit(str(exc)) from None
    except Exception:  # noqa: BLE001 - prevent credential/config disclosure at CLI boundary
        raise SystemExit(
            "连接失败，请核对 OAuth 配置和网络，确保 8767 空闲。"
        ) from None
