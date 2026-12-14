from datetime import date, timedelta
import hashlib
import json

from Backend.bank import MODES, plan, question
from Backend.store import check, one, rows, job, enqueue, settings, today
from StudyMCP.files import queue_source
from Workers.queue import STATUS, LEASE
import time


def enqueue_request(c, tool, a, origin="ChatGPT"):
    key = hashlib.sha256(json.dumps([tool, a], sort_keys=True).encode()).hexdigest()
    prev = rows(c, "select job_id from dispatch where idempotency_key=?", key)
    if prev:
        return prev[0]["job_id"]
    if tool in ("import_study_pdf", "grade_exam"):
        jid = queue_source(c, a)
    elif tool in ("generate_exam", "generate_variants"):
        variant = tool == "generate_variants"
        ids = a.get("question_ids", [])
        subjects = {question(c, i)["subject"] for i in ids}
        subject = a.get("subject") or (
            "数学" if len(subjects) > 1 else next(iter(subjects))
        )
        for i in a.get("excluded_question_ids", []):
            question(c, i)
        kind = a.get("exam_type", "专项")
        day = a.get("exam_date", today())
        when = date.fromisoformat(day)
        if kind != "专项":
            check(when.weekday() == 6 and subject in ("数学", "SS"), "周月测按周日分卷")
            check(
                (kind == "月测") == ((when + timedelta(days=7)).month != when.month),
                "月末冲突",
            )
            existing = rows(
                c,
                """select id from jobs where type='generate_exam'
                and json_extract(config,'$.scheduled')=? and json_extract(config,'$.subject')=?
                and json_extract(config,'$.category') in ('月测','周测') and status!='已取消'""",
                day,
                subject,
            )
            if existing:
                return existing[0]["id"]
        monthly = kind == "月测"
        history = a.get("historical_knowledge_ratio", 40 if monthly else 30)
        novel = a.get("novel_question_ratio", 30 if monthly else 20)
        check(
            a.get("new_knowledge_ratio", 100 - history - novel) + history + novel
            == 100,
            "比例合计错误",
        )
        count = a["question_count"]
        modes = list(a.get("variant_modes", MODES))
        cross = a.get("allow_cross_chapter", True)
        if not cross and "跨章节综合" in modes:
            modes.remove("跨章节综合")
        weights = settings(c)["weights"].copy()
        if not a.get("weak_point_priority", True):
            weights["薄弱"] = 0
        cfg = dict(
            subject=subject,
            category=kind,
            scheduled=day,
            count=count,
            minutes=a.get("duration_minutes", 120 if monthly else 90),
            total=a.get("total_score", 10 * count),
            modes=modes,
            history=0 if variant else history,
            novel=100 if variant else novel,
            difficulty=a.get("difficulty", "均衡"),
            topics=a.get("knowledge_point_ids", []),
            weights=weights,
            excluded_question_ids=a.get("excluded_question_ids", []),
            question_ids=ids,
            allow_cross_chapter=cross,
        )
        jid = plan(c, cfg, tool)
    elif tool == "verify_questions":
        check(all(question(c, i)["due"] for i in a["question_ids"]), "未发布")
        jid = enqueue(c, tool, query={"ids": a["question_ids"]})
    elif tool == "generate_study_report":
        b = date.fromisoformat(a["end_date"])
        start = {
            "daily": b,
            "weekly": b - timedelta(days=b.weekday()),
            "monthly": b.replace(day=1),
        }[a["period"]]
        jid = enqueue(
            c, "generate_report", query={**a, "start_date": start.isoformat()}
        )
    else:
        raise ValueError("无效请求")
    if (
        tool in ("import_study_pdf", "grade_exam")
        and one(c, "select origin from dispatch where job_id=?", jid)["origin"]
        == "local"
    ):
        return jid
    c.execute(
        "update dispatch set origin=?,idempotency_key=? where job_id=? and idempotency_key is null",
        (origin, key, jid),
    )
    return jid


def task(c, jid):
    j = job(c, jid)
    d = one(c, "select * from dispatch where job_id=?", jid)
    status = STATUS[j["status"]]
    if status == "running" and d["stage"] == "validating":
        status = "validating"
    if (
        status == "running"
        and d["worker_id"]
        and (d["heartbeat_at"] or 0) < time.time() - LEASE
    ):
        status = "interrupted"
        d["stage"] = None
        d["error_code"] = "LEASE_EXPIRED"
    result = j["result"] or {}
    return dict(
        job_id=jid,
        task_type=j["type"],
        status=status,
        current_stage=d["stage"] or status,
        created_at=j["created"],
        started_at=d["started_at"],
        finished_at=d["finished_at"],
        completed_steps=json.loads(d["completed_steps"]),
        retry_count=d["retry_count"],
        awaiting_review=status == "awaiting_review",
        error_code=d["error_code"],
        error_message=d["error_code"] or ("请在本地审核" if j["error"] else None),
        next_job_id=result.get("verify") if isinstance(result, dict) else None,
        artifact_ids=[x["artifact_id"] for x in artifacts(c, jid)],
    )


def artifacts(c, jid=None, eid=None):
    out = []
    for e in rows(c, "select id,status from exams"):
        x = e["id"]
        if eid and x != eid:
            continue
        if (
            not jid
            or x == jid
            or c.execute(
                "select 1 from dispatch where parent=? and job_id=?", (x, jid)
            ).fetchone()
        ):
            out.append(
                dict(artifact_id="paper-" + x, exam_id=x, job_id=x, kind="paper")
            )
        if e["status"] == "已批改":
            for g in rows(
                c,
                "select id from jobs where type='grade_exam' and status='执行完成' and json_extract(query,'$.exam')=?",
                x,
            ):
                if not jid or jid == g["id"]:
                    out.append(
                        dict(
                            artifact_id="grade-" + x,
                            exam_id=x,
                            job_id=g["id"],
                            kind="grade",
                        )
                    )
    if not eid:
        for g in rows(
            c, "select id from jobs where type='generate_report' and status='执行完成'"
        ):
            if not jid or jid == g["id"]:
                out.append(
                    dict(artifact_id="report-" + g["id"], job_id=g["id"], kind="report")
                )
    return out
