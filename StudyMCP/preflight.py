"""Check the project binary and fixed loopback discovery routes only."""

import hashlib
import json

import httpx

from Backend.store import BASE, one, tx
from StudyMCP.auth import load
from StudyMCP.schemas import TOOLS, WIDGET_URI

EXE_HASH = "c1a06b0ee0f6f5c50eef66069d97a1936188420717f20f9461e39d5f127932a4"
BINARY = BASE / ".tools/tunnel-client.exe"
URL = "http://127.0.0.1:8767"


def verify_binary():
    if not BINARY.is_file():
        raise ValueError("未安装项目版客户端")
    if BINARY.is_symlink() or BINARY.parent.is_symlink() or BINARY.parent.is_junction():
        raise ValueError("拒绝链接目录")
    with BINARY.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != EXE_HASH:
            raise ValueError("文件与固定版本不符，请重新核对")


def binary_status():
    try:
        verify_binary()
    except ValueError as exc:
        return str(exc)
    return "0.0.23 · 本机文件校验通过"


def probe(http, policy):
    discovery = http.get("/.well-known/oauth-protected-resource/mcp")
    if discovery.status_code == 503:
        return "服务运行中，尚未加载 OAuth 配置"
    if discovery.status_code != 200 or not policy:
        return "发现端点与本机配置不符"
    meta = discovery.json()
    if (
        meta.get("resource") != policy.resource
        or meta.get("authorization_servers") != [policy.issuer]
        or set(meta.get("scopes_supported", [])) != set(policy.scopes)
    ):
        return "服务配置不一致，请检查数据根并重启 MCP"

    def call(method, params):
        r = http.post(
            "/mcp",
            headers={"Accept": "application/json, text/event-stream"},
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        )
        r.raise_for_status()
        return r.json()["result"]

    catalog = call("tools/list", {})["tools"]
    if {t["name"] for t in catalog} != set(TOOLS):
        return "工具清单不一致，请重启 MCP"
    for item in catalog:
        spec = TOOLS[item["name"]]
        for k in ("inputSchema", "outputSchema", "securitySchemes", "_meta"):
            if item.get(k) != spec[k]:
                return "工具契约不一致，请重启 MCP"
    ui = call("resources/read", {"uri": WIDGET_URI})["contents"][0]
    if ui["mimeType"] != "text/html;profile=mcp-app" or ui["text"] != (
        BASE / "StudyMCP/transfer.html"
    ).read_text(encoding="utf8"):
        return "文件组件版本不一致"
    return f"本机发现通过 · {len(catalog)} 个工具及文件组件"


def check_local():
    report = {"远程连接": "未探测，不代表账号已连接"}
    try:
        report["隧道客户端"] = binary_status()
    except OSError:
        report["隧道客户端"] = "无法校验本机文件"
    try:
        policy = load()
    except Exception:
        policy = None
        report["OAuth"] = "配置无效，请检查公钥、资源和受众"
    if policy:
        report["OAuth"] = "本机配置通过格式检查，未登录或验签"
        with tx(False) as c:
            limited = one(c, "select scopes from grants where id=1")["scopes"]
        scopes = set(policy.scopes)
        if limited is not None:
            scopes &= set(json.loads(limited))
        for label, names in {
            "学习归档": ["upload_study_files", "get_task_status", "list_study_sources"],
            "出卷与取卷": ["generate_exam", "get_task_status", "get_exam_paper"],
            "交卷及成绩": ["upload_exam_answer", "get_exam_results"],
        }.items():
            required = {
                s for n in names for s in TOOLS[n]["securitySchemes"][0]["scopes"]
            }
            missing = required - scopes
            report[label] = (
                "本机上限缺少 " + ", ".join(sorted(missing))
                if missing
                else "本机上限满足，实际授权待确认"
            )
    else:
        report.setdefault("OAuth", "未配置，请先准备授权服务和公开签名密钥")
    try:
        with httpx.Client(
            base_url=URL, timeout=3.0, follow_redirects=False, trust_env=False
        ) as http:
            report["MCP 服务"] = probe(http, policy)
    except httpx.ConnectError:
        report["MCP 服务"] = "8767 未响应"
    except Exception:
        report["MCP 服务"] = "发现检查失败，请核对端口和服务版本"
    return report
