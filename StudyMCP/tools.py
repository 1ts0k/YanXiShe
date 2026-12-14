import hashlib
from jsonschema import Draft202012Validator, FormatChecker
from Backend.store import check, tx, job, rows, one, path, today, settings
from StudyMCP.schemas import TOOLS, WRITE, CHUNK_SIZE, WIDGET_LIMIT
from StudyMCP.files import upload
from StudyMCP.jobs import task, artifacts, enqueue_request
from Workers.queue import control
from StudyMCP.queries import (
    page,
    locked,
    daily,
    study,
    progress,
    questions,
    sources,
    exams,
)


def file_bytes(c, aid):
    check(any(x["artifact_id"] == aid for x in artifacts(c)), "无产物")
    kind, jid = aid.split("-", 1)
    if kind == "paper":
        folder = one(c, "select folder from exams where id=?", jid)["folder"]
        check(
            folder
            in ["Exams/" + x + "/" + jid for x in ("Monthly", "Weekly", "Special")],
            "文件异常",
        )
        data = path(folder + "/paper.pdf").read_bytes()
        check(data.startswith(b"%PDF-"), "文件异常")
        return data, "application/pdf"
    check(not locked(c), "闭卷")
    if kind == "grade":
        return one(c, "select report from exams where id=? and status='已批改'", jid)[
            "report"
        ].encode(), "application/json"
    return job(c, jid)["result"]["text"].encode(), "text/plain"


def route(c, name, a):
    if name == "open_study_uploader":
        exam = a.get("exam_id")
        if exam:
            check(not ({"subject", "study_date"} & a.keys()), "交卷不预填学习信息")
            one(c, "select id from exams where id=? and status='待作答'", exam)
        return dict(
            mode="exam" if exam else "study",
            exam_id=exam,
            study_date=a.get("study_date"),
            subject=a.get("subject"),
        )

    if name in (
        "generate_exam",
        "generate_variants",
        "verify_questions",
        "grade_exam",
        "import_study_pdf",
        "generate_study_report",
    ):
        return task(c, enqueue_request(c, name, a))
    if name in ("cancel_task", "retry_task"):
        control(c, a["job_id"], name.split("_")[0])
        return task(c, a["job_id"])
    if name in ("list_tasks", "get_pending_reviews"):
        items = []
        for r in rows(c, "select id,status from jobs order by rowid desc"):
            if name == "get_pending_reviews" and r["status"] != "等待审核":
                continue
            v = task(c, r["id"])
            if a.get("status", v["status"]) == v["status"]:
                items.append(v)
        return {"items": page(items, a)}
    if name in ("get_task_status", "get_task_result"):
        t = task(c, a["job_id"])
        if name == "get_task_status":
            return t
        r = job(c, a["job_id"])["result"] or {}
        safe = (
            {k: r[k] for k in ("ids", "nodes", "verify") if k in r}
            if t["status"] == "completed"
            else {}
        )
        if t["task_type"] == "grade_exam":
            safe["exam_id"] = job(c, a["job_id"])["query"]["exam"]
        if t["task_type"] == "verify_questions" and t["status"] == "completed":
            safe["verified_count"] = len(r["checks"])
        return dict(task=t, result=safe)
    if name == "list_artifacts":
        return {"items": page(artifacts(c, a.get("job_id"), a.get("exam_id")), a)}
    if name == "submit_daily_report":
        return daily(c, a)
    if name in ("list_study_sources", "get_source_detail"):
        return sources(c, a)
    if name in (
        "get_daily_report",
        "get_accountability_summary",
        "get_study_summary",
        "get_study_plan",
    ):
        return study(c, name, a)
    if name in (
        "get_weak_points",
        "get_mastery_report",
        "get_due_reviews",
        "get_study_progress",
    ):
        return progress(c, name, a)
    if name in (
        "search_questions",
        "get_question_detail",
        "get_related_questions",
        "get_knowledge_relations",
    ):
        return questions(c, name, a)
    if name in (
        "list_exams",
        "get_exam_detail",
        "get_exam_analysis",
        "get_exam_results",
    ):
        return exams(c, name, a)
    raise ValueError("未知工具")


def execute(name, args, policy):
    spec = TOOLS[name]
    schema = spec["inputSchema"]
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(args)
    a = {
        k: v["default"] for k, v in schema["properties"].items() if "default" in v
    } | args
    if "study_date" in a:
        check(a["study_date"] <= today(), "未来日期")
    validate = Draft202012Validator(spec["outputSchema"]).validate
    blob = None
    if a.get("subject") == "PO" or any(
        x.get("subject") == "PO" for x in a.get("subject_records", [])
    ):
        with tx(False) as c:
            check(settings(c)["politics"], "政治停用")
    if name.startswith("upload_"):
        out = upload(a, policy.download_hosts)
        validate(out)
    else:
        with tx(name in WRITE) as c:
            if name in ("get_artifact", "get_exam_paper", "read_artifact_chunk"):
                aid = a.get("artifact_id") or "paper-" + a["exam_id"]
                data, mime = file_bytes(c, aid)
                sha = hashlib.sha256(data).hexdigest()
                if name == "read_artifact_chunk":
                    check(
                        sha == a["sha256"] and len(data) <= WIDGET_LIMIT,
                        "产物版本或大小不符",
                    )
                    start = a["index"] * CHUNK_SIZE
                    blob = data[start : start + CHUNK_SIZE]
                    check(blob, "超出文件边界")
                    out = dict(
                        artifact_id=aid,
                        sha256=sha,
                        index=a["index"],
                        size=len(blob),
                        last=start + len(blob) == len(data),
                    )
                else:
                    if len(data) <= 4 * 1024**2:
                        blob = data
                        delivery = "mcp_embedded_resource"
                    else:
                        delivery = (
                            "widget_chunks"
                            if len(data) <= WIDGET_LIMIT
                            else "local_only"
                        )
                    if policy.public_download:
                        delivery = policy.resource[:-4] + "/artifacts/" + aid
                    out = dict(
                        artifact_id=aid,
                        mime_type=mime,
                        size=len(data),
                        sha256=sha,
                        delivery=delivery,
                    )
            else:
                out = route(c, name, a)
            validate(out)
    return out, blob
