"""No remote exposure, credentials or implicit worker startup."""

import argparse
from Backend.store import path, init, tx, rows, one, backup
from StudyMCP.auth import load
from Workers.executor import diagnostics


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["stop", "backup", "doctor", "integrity", "preflight"]
    )
    action = parser.parse_args().action
    if action == "preflight":
        from StudyMCP.preflight import check_local

        for label, info in check_local().items():
            print(label, "·", info)
        return
    if action == "stop":
        for name in ("mcp", "worker"):
            f = path("Database/" + name + ".stop")
            if f.parent.exists():
                f.touch()
        print("已请求停止 MCP 与 Worker。网页独立运行。")
        return
    init()
    if action == "backup":
        print(backup())
        return
    if action == "doctor":
        print(diagnostics())
        try:
            p = load()
        except Exception:
            raise SystemExit("OAuth 配置无效，请检查 Config/mcp.json") from None
        print(
            "OAuth 配置已读取，尚未测试签发或隧道"
            if p
            else "未配置 OAuth，工具调用关闭"
        )
        return
    import hashlib

    with tx(False) as c:
        if c.execute("pragma integrity_check").fetchone()[0] != "ok" or rows(
            c, "pragma foreign_key_check"
        ):
            raise SystemExit("数据库完整性检查失败")
        for r in rows(c, "select id,path from files"):
            with path(r["path"]).open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != r["id"]:
                    raise SystemExit("原件校验失败 " + r["id"])
        print("数据库与已登记原件检查通过", one(c, "select count(*) n from files")["n"])


if __name__ == "__main__":
    main()
