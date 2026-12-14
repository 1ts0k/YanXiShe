"""Run a single, user-authorized acceptance with local interactive key entry."""

import asyncio
import re
import sys
import tkinter as tk
from tkinter import ttk

from Backend.store import path
from Scripts import trial, tunnel
from StudyMCP.preflight import verify_binary
from StudyMCP.trial_oauth import LABELS


async def ask(title, details, *, permissions=()):
    window = tk.Tk()
    window.title("研习室 · 隔离联调")
    window.resizable(False, False)
    window.attributes("-topmost", True)
    frame = ttk.Frame(window, padding=24)
    frame.pack()
    ttk.Label(frame, text=title, font=("Microsoft YaHei UI", 14, "bold")).pack(
        anchor="w"
    )
    ttk.Label(frame, text=details, wraplength=480, justify="left").pack(
        anchor="w", pady=14
    )
    confirm = []
    value = ttk.Entry(frame, show="●", width=50, exportselection=False)
    if permissions:
        for name in permissions:
            checked = tk.BooleanVar(master=window, value=False)
            confirm.append(checked)
            ttk.Checkbutton(frame, text=LABELS[name], variable=checked).pack(anchor="w")
    else:
        value.pack(fill="x")
        value.focus_set()
    status = ttk.Label(frame, text="", foreground="#954115")
    status.pack(anchor="w")
    result = None

    def finish(accepted):
        nonlocal result
        if accepted and permissions and not all(c.get() for c in confirm):
            status.configure(text="请核实每项权限，或拒绝该次请求。")
            return
        result = ("yes" if permissions else value.get().strip()) if accepted else ""
        value.delete(0, tk.END)

    window.protocol("WM_DELETE_WINDOW", lambda: finish(False))
    ttk.Button(
        frame,
        text="授权本次请求" if permissions else "确认",
        command=lambda: finish(True),
    ).pack(side="right")
    ttk.Button(
        frame, text="拒绝" if permissions else "结束联调", command=lambda: finish(False)
    ).pack(side="left")
    window.bind("<Escape>", lambda _: finish(False))
    if not permissions:
        window.bind("<Return>", lambda _: finish(True))
    window.update_idletasks()
    window.attributes("-topmost", False)
    try:
        while result is None:
            window.update()
            await asyncio.sleep(0.08)
        return result
    finally:
        window.destroy()


async def runtime_key():
    print("等待本人在本机独立窗口输入短期运行密钥", flush=True)
    return await ask(
        "连接 Study Room MCP",
        "公网检查已通过。仅粘贴本次 Restricted 运行密钥，限 Tunnels Read 和 Use。\n"
        "请勿输入管理员密钥、账号密码或验证码。输入内容不回显、不写入文件。\n"
        "本次仅连接新建的隔离测试库，不会启动云端 Worker。",
    )


async def review(service, tid):
    print("本次公开客户端 ID", service.client, flush=True)
    # Public resource is copied from the verified plugin discovery UI. It is
    # strictly bound to this tunnel. No file operation can approve a user grant.
    resource = path("Config/trial-resource.txt")
    resource.parent.mkdir(exist_ok=True)
    while not resource.exists():
        await asyncio.sleep(0.5)
    service.policy.audience = trial.validate_resource(
        resource.read_text(encoding="utf8").strip(), tid
    )
    with path("Config/mcp.json").open("x", encoding="utf8") as f:
        f.write(service.policy.model_dump_json(indent=2))
    print("资源绑定完成，等待浏览器配对。", flush=True)
    while True:
        service.prune()
        if not any(not req["approved"] for req in service.pending.values()):
            await asyncio.sleep(0.5)
            continue
        number = (
            await ask(
                "确认是你发起的 ChatGPT 连接",
                "只输入刚才在自己浏览器授权页看到的 10 位配对码。\n"
                "如果你没有发起连接，请点结束联调。",
            )
        ).upper()
        if not number:
            return
        try:
            scopes = service.lookup(number)
            ok = await ask(
                "核对本次 ChatGPT 权限",
                "请逐项确认下列权限。仅限隔离测试数据，15 分钟内有效。",
                permissions=scopes,
            )
            if ok == "yes":
                service.approve(number, scopes)
                print("本人已完成本地配对。", flush=True)
            else:
                service.pending.pop(number, None)
        except ValueError:
            print("配对未生效。", flush=True)


async def run(tid, callback):
    tunnel.check(
        re.fullmatch(r"tunnel_(?:[a-z0-9]{4}_)?[a-z0-9]{32}", tid), "隧道 ID 错误"
    )
    tunnel.check(
        re.fullmatch(
            r"https://chatgpt\.com/connector/oauth/[a-zA-Z0-9_-]{8,128}", callback
        ),
        "回调错误",
    )
    verify_binary()
    exe = trial.checked_client()
    with trial.bind(8767) as mcp, trial.bind(0) as auth:
        trial.trial_root()
        task = asyncio.create_task(
            trial.run_trial(exe, tid, callback, runtime_key, mcp, auth, review=review)
        )
        try:
            deadline = asyncio.get_running_loop().time() + 3600
            while not task.done():
                if (
                    path("Database/mcp.stop").exists()
                    or asyncio.get_running_loop().time() >= deadline
                ):
                    return
                await asyncio.sleep(0.5)
            await task
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] != "--temporary-auth":
        raise SystemExit("仅供已授权的隔离联调。")
    try:
        asyncio.run(run(*sys.argv[2:]))
    except tunnel.LaunchError as e:
        raise SystemExit(str(e)) from None
    except Exception as e:  # noqa: BLE001 - omit private exception data
        raise SystemExit("隔离联调停止 · " + type(e).__name__) from None
