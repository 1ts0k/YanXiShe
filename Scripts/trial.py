"""Interactive, single-session acceptance. Never attach the formal study archive."""

import asyncio
import contextlib
import hashlib
import logging
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx
import uvicorn

from Backend.store import BASE, init, path, root
from Scripts import tunnel
from StudyMCP.auth import https_origin
from StudyMCP.preflight import verify_binary
from StudyMCP.trial_oauth import LABELS, Trial

CF_HASH = "83e726ed18ea78c5ad5213c4c3a3a27051393950d2bc8ed4de69bec12d14eaae"
LOCAL_HASH = "d0e5ea55d46d0d28e5b55029f5a960b08751594634eb75e43652aeeb0082bcba"


def checked_client():
    exe = BASE / ".tools/cloudflared-2026.12.0.exe"
    expected = LOCAL_HASH
    if not exe.exists():
        exe = Path(shutil.which("cloudflared.exe") or "")
        expected = CF_HASH
    tunnel.check(
        exe.is_file()
        and not exe.is_symlink()
        and not exe.parent.is_junction()
        and not exe.parent.is_symlink(),
        "未找到项目支持的 cloudflared",
    )
    with exe.open("rb") as stream:
        tunnel.check(
            hashlib.file_digest(stream, "sha256").hexdigest() == expected,
            "请先核对官方 Windows x64 cloudflared 摘要",
        )
    return str(exe.resolve())


def bind(port):
    sock = socket.socket()
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("127.0.0.1", port))
        return sock
    except OSError:
        sock.close()
        raise


def trial_root():
    # Always generate a fresh directory. Keep test evidence across process exits.
    os.environ["STUDY_HOME"] = tempfile.mkdtemp(prefix="study-acceptance-")
    init()
    print("隔离测试库", root())


def relay_args(exe, port):
    tunnel.check(1024 <= port <= 65535 and port not in {8765, 8767, 8768}, "端口冲突")
    return [
        exe,
        "tunnel",
        "--no-autoupdate",
        "--metrics",
        "127.0.0.1:0",
        "--protocol",
        "http2",
        "--url",
        f"http://127.0.0.1:{port}",
    ]


async def address(reader):
    while line := await reader.readline():
        if b"status 429" in line:
            raise tunnel.LaunchError("Cloudflare 暂时限流，请稍后再试")
        found = re.search(rb"https://[a-z0-9-]{3,63}\.trycloudflare\.com(?=\s|$)", line)
        if found:
            return found[0].decode("ascii")
    raise tunnel.LaunchError("未能取得临时授权地址")


async def drain(reader):
    while await reader.read(8192):
        pass


@contextlib.asynccontextmanager
async def relay(exe, port):
    with tempfile.TemporaryDirectory(prefix="study-auth-") as directory:
        proc = await asyncio.create_subprocess_exec(
            *relay_args(exe, port),
            cwd=directory,
            env=tunnel.isolated_env(directory),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        consumer = None
        try:
            issuer = await asyncio.wait_for(address(proc.stdout), 45)
            consumer = asyncio.create_task(drain(proc.stdout))
            yield issuer, proc
        finally:
            await tunnel.close_process(proc)
            if consumer:
                await consumer


def validate_resource(value, tunnel_id):
    origin = https_origin(value)
    if not (origin == "https://api.openai.com" or origin.endswith(".openai.com")):
        raise ValueError("资源域名不符")
    if value != origin + "/v1/mcp/" + tunnel_id:
        raise ValueError("资源与已登记的隧道不符")
    return value


async def console_line(prompt):
    # Keep servicing both HTTP endpoints while the local operator reviews a grant.
    import msvcrt

    print(prompt, end="", flush=True)
    buf = []
    while True:
        if not msvcrt.kbhit():
            await asyncio.sleep(0.05)
            continue
        c = msvcrt.getwch()
        if c in ("\r", "\n"):
            print()
            return "".join(buf).strip()
        if c in ("\x00", "\xe0"):
            msvcrt.getwch()
        elif c == "\x03":
            raise asyncio.CancelledError()
        elif c == "\b" and buf:
            buf.pop()
        elif c.isprintable() and len(buf) < 512:
            buf.append(c)


async def operator(trial, tunnel_id):
    print("请在插件高级 OAuth 设置中重试元数据发现，核对回调地址和资源。")
    print("本次公开客户端 ID", trial.client)
    print("选择用户自定义 OAuth 客户端，Token 身份验证方法为 none。")
    print("以下输入隐藏，输入 q 回车退出。")
    while True:
        value = await console_line("粘贴 ChatGPT 实际显示的资源 HTTPS 地址 > ")
        if value == "q":
            return
        try:
            trial.policy.audience = validate_resource(value, tunnel_id)
            break
        except ValueError:
            print("地址和该隧道不符，未开放授权。请检查发现结果，不要猜测。")
    path("Config").mkdir(exist_ok=True)
    with path("Config/mcp.json").open("x", encoding="utf8") as cfg:
        cfg.write(trial.policy.model_dump_json(indent=2))
    print("可以在 ChatGPT 发起授权。授权上限为本次确认的权限，令牌有效期 15 分钟。")
    while True:
        code = (await console_line("请输入本人浏览器显示的配对码，q 退出 > ")).upper()
        if code == "Q":
            return
        try:
            scopes = trial.lookup(code)
            print("仅限本机隔离测试库", "、".join(LABELS[s] for s in scopes))
            for scope in scopes:
                if scope in {"sources:upload", "exams:create"} and (
                    await console_line("允许" + LABELS[scope] + "？输入 yes 同意 > ")
                    != "yes"
                ):
                    raise ValueError("未授权")
            if (
                await console_line("确认以上全部权限并授权本次请求？输入 yes > ")
                == "yes"
            ):
                trial.approve(code, scopes)
                print("已授权，请在配对页点返回 ChatGPT。")
        except ValueError:
            print("未授权或配对码失效。")


class LocalServer(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self):
        # asyncio.run owns Ctrl+C for both servers and both child processes.
        yield


async def wait_for_metadata(trial, proc):
    # Quick Tunnel URLs may be assigned before DNS and the HTTPS path are ready.
    async with httpx.AsyncClient(
        trust_env=False, follow_redirects=False, timeout=4
    ) as client:
        reason = "等待连接"
        for _ in range(22):
            tunnel.check(proc.returncode is None, "临时授权服务已断开")
            try:
                base = trial.policy.issuer
                res = await client.get(base + "/.well-known/oauth-authorization-server")
                reason = f"HTTP {res.status_code}"
                if res.status_code == 200 and res.json().get("issuer") == base:
                    keys = await client.get(base + "/jwks")
                    if keys.status_code == 200 and keys.json() == trial.policy.jwks:
                        for endpoint in ("/mcp", "/api/state", "/"):
                            r = await client.get(base + endpoint)
                            tunnel.check(
                                r.status_code == 404, "授权服务路由隔离检查未通过"
                            )
                        print(
                            "公网授权元数据与公钥匹配，/mcp、/api/state 和根路径均为 404。",
                            flush=True,
                        )
                        return
            except tunnel.LaunchError:
                raise
            except (httpx.HTTPError, ValueError, AttributeError) as exc:
                reason = type(exc).__name__
            if _ in (3, 10, 18):
                print("等待临时地址公开发现", reason, flush=True)
            await asyncio.sleep(3)
    raise tunnel.LaunchError("临时授权地址尚不可达，未启动官方隧道 · " + reason)


async def run_trial(
    exe, tunnel_id, callback, key, mcp_sock, auth_sock, *, review=operator
):
    from StudyMCP.server import create_app

    logging.getLogger("mcp").setLevel(logging.CRITICAL)
    async with relay(exe, auth_sock.getsockname()[1]) as (issuer, proc):
        # A random, unadvertised placeholder never authorizes a real resource.
        trial = Trial(
            issuer, "https://pending.invalid/" + secrets.token_hex(32), callback
        )
        args = tunnel.flags(tunnel_id, trial.policy)
        servers = [
            LocalServer(
                uvicorn.Config(
                    app, access_log=False, log_level="critical", proxy_headers=False
                )
            )
            for app in (trial.app(), create_app(trial.policy))
        ]
        tasks = [
            asyncio.create_task(s.serve(sockets=[sock]))
            for s, sock in zip(servers, (auth_sock, mcp_sock), strict=True)
        ]
        with tempfile.TemporaryDirectory(prefix="study-trial-runtime-") as directory:
            env = tunnel.isolated_env(directory)
            try:
                while not all(s.started for s in servers):
                    tunnel.check(not any(t.done() for t in tasks), "本机服务启动失败")
                    await asyncio.sleep(0.1)
                await asyncio.to_thread(tunnel.check_service, trial.policy)
                await wait_for_metadata(trial, proc)
                if callable(key):
                    prompt = asyncio.create_task(key())
                    lost = asyncio.create_task(proc.wait())
                    try:
                        done, _ = await asyncio.wait(
                            [prompt, lost, *tasks],
                            timeout=900,
                            return_when=asyncio.FIRST_COMPLETED,
                        )
                        tunnel.check(
                            prompt in done
                            and lost not in done
                            and not any(t.done() for t in tasks),
                            "等待密钥超时或本机服务已退出",
                        )
                        key = prompt.result()
                    finally:
                        prompt.cancel()
                        lost.cancel()
                        await asyncio.gather(prompt, lost, return_exceptions=True)
                    del prompt, lost, done
                    tunnel.check(
                        key.startswith("sk-")
                        and not key.startswith("sk-admin-")
                        and not re.search(r"\s", key),
                        "已取消或密钥类型错误",
                    )
                tunnel.check(proc.returncode is None, "临时授权服务已断开")
                env["CONTROL_PLANE_API_KEY"] = key
                del key
                print("仅授权服务的临时地址", issuer, flush=True)
                tasks.extend(
                    [
                        asyncio.create_task(proc.wait()),
                        asyncio.create_task(tunnel.connect(args, directory, env)),
                        asyncio.create_task(review(trial, tunnel_id)),
                    ]
                )
                done, _ = await asyncio.wait(
                    tasks, timeout=3600, return_when=asyncio.FIRST_COMPLETED
                )
                for task in done:
                    task.result()
            finally:
                env.clear()
                for task in tasks[2:]:
                    task.cancel()
                await asyncio.gather(*tasks[2:], return_exceptions=True)
                for s in servers:
                    s.should_exit = True
                await asyncio.gather(*tasks[:2], return_exceptions=True)


def main():
    tunnel.check(
        os.name == "nt" and sys.stdin.isatty() and sys.stdout.isatty(),
        "请在本机 Windows 控制台运行",
    )
    verify_binary()
    exe = checked_client()
    print("仅适用于合成样例。本次将通过 Cloudflare 临时开放独立 OAuth 授权服务。")
    print("Cloudflare 会处理授权码和测试令牌。学习服务仅走 OpenAI 官方隧道。")
    print("最多运行 60 分钟。请勿关闭窗口，结束请按 Ctrl+C。不会启动 Worker。")
    if input("确认仅使用隔离数据并同意临时授权服务，输入 TEST > ").strip() != "TEST":
        return
    tid = input("Study Room MCP 的完整隧道 ID > ").strip()
    tunnel.check(
        re.fullmatch(r"tunnel_(?:[a-z0-9]{4}_)?[a-z0-9]{32}", tid), "隧道 ID 错误"
    )
    callback = input("本次插件高级 OAuth 设置中的回调 URL > ").strip()
    tunnel.check(
        re.fullmatch(
            r"https://chatgpt\.com/connector/oauth/[a-zA-Z0-9_-]{8,128}", callback
        ),
        "回调 URL 错误",
    )
    with bind(8767) as mcp, bind(0) as auth:
        trial_root()

        async def get_key():
            return await console_line(
                "仅粘贴受限的 Tunnels Read + Use 运行密钥（隐藏）> "
            )

        asyncio.run(run_trial(exe, tid, callback, get_key, mcp, auth))


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError, asyncio.CancelledError):
        print("已退出")
    except tunnel.LaunchError as exc:
        raise SystemExit(str(exc)) from None
    except Exception:  # noqa: BLE001 - no secrets, request bodies or provider diagnostics
        raise SystemExit("连接未完成，检查客户端版本、网络及本机端口。") from None
