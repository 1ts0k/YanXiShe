"""Local web console. Never mounted on the MCP listener."""

import json
import time
from Backend.store import rows, one, check, audit, job
from StudyMCP.auth import load, set_grants
from StudyMCP.jobs import artifacts
from StudyMCP.queries import sources
from Workers.queue import control, approve

_cache = (0, {})


def diagnose():
    global _cache
    if time.monotonic() - _cache[0] > 60 or not _cache[1]:
        from Workers.executor import diagnostics

        _cache = (time.monotonic(), diagnostics())
    return _cache[1]


def dashboard(c, jobs):
    try:
        p = load()
        configured = "已配置" if p else "未配置"
    except Exception:
        p = None
        configured = "配置无效"
    g = one(c, "select * from grants where id=1")
    scopes = p.scopes if p else []
    if g["scopes"] is not None:
        scopes = sorted(set(scopes) & set(json.loads(g["scopes"])))
    services = {
        s["name"]: json.loads(s["detail"])
        for s in rows(c, "select * from services where heartbeat>?", time.time() - 20)
    }
    state = {
        d["job_id"]: d
        for d in rows(
            c,
            "select job_id,origin,stage,worker_id,retry_count,finished_at from dispatch",
        )
    }
    files = artifacts(c)
    for j in jobs:
        d = state[j["id"]]
        j.update(
            origin=d["origin"],
            stage=d["stage"],
            worker=bool(d["worker_id"]),
            retries=d["retry_count"],
            artifacts=[x["artifact_id"] for x in files if x["job_id"] == j["id"]],
        )
        if j["status"] == "执行完成":
            r = job(c, j["id"])["result"] or {}
            if j["type"] == "import_pdf":
                j["summary"] = (
                    f"关联 {len(r.get('ids', []))} 道题、{len(r.get('nodes', []))} 个知识点"
                )
            if r.get("verify"):
                j["summary"] = "请跟踪独立验证 " + r["verify"]
    return dict(
        configured=configured,
        account=p.subject if p else None,
        scopes=scopes,
        available=p.scopes if p else [],
        services=services,
        receipts=[f for f in sources(c, {"limit": 1000000})["items"] if f["received"]],
        audit=rows(c, "select * from bridge_audit order by id desc limit 50"),
        reports=rows(
            c,
            "select day,version,created,payload from daily_reports order by id desc limit 30",
        ),
    )


def local_action(c, action, d):
    if action == "permissions":
        set_grants(c, d["scopes"])
    elif action == "queue":
        if d["action"] == "approve":
            approve(c, d["job_id"])
        else:
            control(c, d["job_id"], d["action"])
    elif action == "clarify":
        j = job(c, d["job_id"])
        check(
            j["status"] == "等待审核" and 0 < len(d["text"].strip()) <= 2000,
            "需填写明确的审核意见",
        )
        audit(c, "审核意见", dict(job_id=j["id"], text=d["text"]))
        c.execute(
            "update jobs set query=json_set(query,'$.clarification',?) where id=?",
            (d["text"], j["id"]),
        )
        audit(c, "任务", j["id"])
    else:
        raise ValueError("无效操作")
    return {"ok": True}
