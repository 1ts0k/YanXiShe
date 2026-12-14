import asyncio
import hashlib
import json
import re
import sqlite3
from contextlib import asynccontextmanager
from datetime import date, timedelta
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from Backend.bank import MODES, REL, add_node, expand, link, log, plan, question
from Backend.incremental import (
    add_region,
    list_uploads,
    register_upload,
    request_fingerprint,
    start_session,
)
from Backend.learning import ERRORS
from Backend.reviews import defer as defer_review
from Backend.reviews import event as review_event
from Backend.reviews import generate as generate_reviews
from Backend.reviews import self_assess, strict_submit, today_session
from Backend.reviews import set_budget as set_review_budget
from Backend.store import (
    BASE,
    DEFAULT,
    SUB,
    WEIGHTS,
    archive,
    audit,
    backup,
    check,
    daily_backup,
    dump,
    enqueue,
    init,
    one,
    path,
    root,
    rows,
    settings,
    today,
    tx,
)
from StudyMCP.local import dashboard, diagnose, local_action


@asynccontextmanager
async def lifespan(app):
    init()

    async def autosave():
        while True:
            await asyncio.sleep(1800)
            await asyncio.to_thread(daily_backup)

    t = asyncio.create_task(autosave())
    yield
    t.cancel()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
REQUIRED_UPLOADS = File(...)
MAX_BATCH_BYTES = 150 * 1024**2
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
)


@app.middleware("http")
async def local(req: Request, next):
    origin = req.headers.get("origin")
    if (origin and urlsplit(origin).netloc != req.headers["host"]) or (
        req.method != "GET" and req.headers.get("x-study") != "local"
    ):
        return JSONResponse({"detail": "仅允许本机同源请求"}, 403)
    r = await next(req)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "SAMEORIGIN"
    r.headers["Cache-Control"] = "no-store"
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; font-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'"
    )
    return r


async def invalid(req, exc):
    return JSONResponse({"detail": str(exc)}, 400)


for error in [ValueError, KeyError, sqlite3.IntegrityError, TypeError]:
    app.add_exception_handler(error, invalid)


def schedule(start):
    t = max(date.today(), date.fromisoformat(start))
    t += timedelta(days=6 - t.weekday())
    result = []
    for _ in range(6):
        nxt = t + timedelta(days=7)
        result.append(
            {"day": t.isoformat(), "kind": "月测" if t.month != nxt.month else "周测"}
        )
        t = nxt
    return result


def public(c):
    cfg = settings(c)
    exams = rows(c, "select * from exams order by rowid desc")
    locked = set()
    for e in exams:
        items = json.loads(e.pop("items"))
        e.pop("folder")
        e["config"] = json.loads(e["config"])
        if e["status"] != "已批改":
            locked.update(i["id"] for i in items)
            e["config"] = {
                k: e["config"][k]
                for k in [
                    "category",
                    "total",
                    "minutes",
                    "subject",
                    "count",
                    "scheduled",
                ]
                if k in e["config"]
            }
        else:
            e["report"] = json.loads(e["report"])
    qs = []
    for r in rows(c, "select * from questions where due is not null order by due,id"):
        if r["id"] in locked:
            continue
        q = expand(r)
        qs.append(
            {
                k: q[k]
                for k in [
                    "id",
                    "subject",
                    "chapter",
                    "body",
                    "topic",
                    "topic_id",
                    "secondary",
                    "difficulty",
                    "kind",
                    "level",
                    "last",
                    "due",
                    "source",
                    "errors",
                    "verification",
                ]
            }
        )
    jobs = rows(
        c,
        """select id,type,status,created,error,
      case when type in ('generate_report','analyze_questions') and status='执行完成' then json_extract(result,'$.text') end as text
      from jobs order by rowid desc""",
    )
    return dict(
        demo=root().is_relative_to(BASE / "Tests"),
        today=today(),
        config=cfg,
        subjects=SUB,
        modes=MODES,
        relations=REL,
        errors=ERRORS,
        root=str(root()),
        questions=qs,
        exams=exams,
        jobs=jobs,
        bridge=dashboard(c, jobs),
        schedule=schedule(cfg["start"]),
        nodes=rows(c, "select * from nodes"),
        edges=rows(c, "select * from edges"),
        notes=rows(c, "select * from notes"),
        logs=rows(c, "select * from logs order by day desc,id desc"),
        attempts=[
            dict(r, detail=json.loads(r["detail"]))
            for r in rows(c, "select * from attempts order by id desc")
            if r["qid"] not in locked
        ],
        files=rows(c, "select id,name,created,pages from files order by rowid desc"),
        backups=sorted(
            [p.name for p in path("Backups").glob("*.sqlite3")], reverse=True
        ),
    )


@app.post("/api/bridge/preflight")
def check_mcp():
    from StudyMCP.preflight import check_local

    return check_local()


@app.get("/api/diagnostics")
def diagnostics():
    return diagnose()


@app.get("/api/state")
def state():
    with tx(False) as c:
        return public(c)


@app.get("/api/questions/{qid}")
def detail(qid: str):
    with tx(False) as c:
        q = question(c, qid)
        check(
            q["due"]
            and not c.execute(
                "select 1 from exams where status!='已批改' and instr(items,?)", (qid,)
            ).fetchone(),
            "闭卷或草稿中",
        )
        q["origins"] = rows(c, "select * from origins where qid=?", qid)
        q["changes"] = rows(
            c, "select * from changes where target=? order by id desc", qid
        )
        return q


@app.get("/api/file/{fid}")
def file(fid: str, page: int = 0):
    with tx(False) as c:
        f = one(c, "select * from files where id=?", fid)
        check(0 <= page <= f["pages"], "页码无效")
        p = path(f["path"])
        return FileResponse(p.parent / f"{page}.png" if page else p)


@app.get("/api/picture/{name}")
def pic(name: str):
    check(re.fullmatch(r"[a-zA-Z0-9_-]+\.png", name), "图片名无效")
    return FileResponse(path("Questions/" + name))


@app.get("/api/exam/{eid}/{kind}")
def paper(eid: str, kind: str):
    with tx(False) as c:
        e = one(c, "select * from exams where id=?", eid)
        check(
            kind == "paper"
            or (
                e["status"] == "已批改"
                and kind in ["solution", "rubric", "coverage", "sources", "cards"]
            ),
            "完成批改后解锁",
        )
        if kind == "cards":
            return FileResponse(
                path("Answers/" + eid + "-cards.md"), filename="MarginNote.md"
            )
        return FileResponse(
            path(e["folder"] + "/" + kind + ".pdf"), media_type="application/pdf"
        )


@app.post("/api/upload")
def upload(file: UploadFile, exam: str = Form(""), day: str = Form(""), review_item: str = Form("")):
    with tx() as c:
        return archive(
            c,
            file.filename,
            file.file.read(150 * 1024**2 + 1),
            exam or None,
            day or None,
            review_item=review_item or None,
        )


@app.post("/api/study-uploads")
def study_upload(
    files: list[UploadFile] = REQUIRED_UPLOADS,
    upload_mode: str = Form("single"),
    submission_type: str = Form("study_material"),
    processing_mode: str = Form("confirm"),
    study_date: str = Form(""),
    idempotency_key: str = Form(""),
    question_id: str = Form(""),
    attempt_id: str = Form(""),
    activity_type: str = Form("original"),
    attempt_status: str = Form("unknown"),
    independence: str = Form("unknown"),
    elapsed_seconds: str = Form(""),
    hint_used: str = Form(""),
    answer_viewed: str = Form(""),
):
    check(1 <= len(files) <= 24, "每次需要上传 1 至 24 个文件")
    check((upload_mode == "single" and len(files) == 1) or (upload_mode == "batch" and len(files) >= 1), "上传模式与文件数量不匹配")
    payloads = []
    total_bytes = 0
    for file in files:
        payload = file.file.read(MAX_BATCH_BYTES - total_bytes + 1)
        total_bytes += len(payload)
        check(total_bytes <= MAX_BATCH_BYTES, "单次上传总量不能超过 150 MiB")
        payloads.append(payload)
    with tx() as c:
        options = {
            "upload_mode": upload_mode,
            "submission_type": submission_type,
            "processing_mode": processing_mode,
            "study_date": study_date or None,
            "idempotency_key": idempotency_key,
            "question_id": question_id or None,
            "attempt_id": attempt_id or None,
            "activity_type": activity_type,
            "attempt_status": attempt_status,
            "independence": independence,
            "elapsed_seconds": int(elapsed_seconds) if elapsed_seconds else None,
            "hint_used": None if hint_used == "" else int(hint_used),
            "answer_viewed": None if answer_viewed == "" else int(answer_viewed),
        }
        options["request_fingerprint"] = request_fingerprint(options, [
            {"name": file.filename or "upload", "sha256": hashlib.sha256(payload).hexdigest()}
            for file, payload in zip(files, payloads)
        ])
        session, replay = start_session(c, options)
        if replay:
            linked = rows(c, "select * from upload_items where session_id=?", session["id"])
            return {"session_id": session["id"], "items": linked, "idempotent_replay": True}
        processing = options["processing_mode"]
        from pathlib import Path

        results = []
        for file, payload in zip(files, payloads):
            digest = hashlib.sha256(payload).hexdigest()
            source_existed = c.execute("select 1 from files where id=?", (digest,)).fetchone() is not None
            result = archive(c, file.filename or "upload", payload, day=options["study_date"], auto=False)
            result["duplicate"] = source_existed
            job_id = None
            job_status = None
            if processing in ("immediate", "queue") and options["submission_type"] == "study_material":
                existing_job = c.execute(
                    "select id,status from jobs where type='import_pdf' and json_extract(query,'$.file')=? order by rowid desc limit 1",
                    (result["file"],),
                ).fetchone()
                job_id = existing_job["id"] if existing_job else enqueue(
                    c,
                    "import_pdf",
                    [one(c, "select path from files where id=?", result["file"])["path"], str(Path(one(c, "select path from files where id=?", result["file"])["path"]).parent / "index.json")],
                    {"file": result["file"], "day": options["study_date"], "upload_session_id": session["id"]},
                )
                job_status = existing_job["status"] if existing_job else "等待执行"
                if processing == "immediate":
                    c.execute("update dispatch set priority=max(priority,100) where job_id=?", (job_id,))
            result["job"] = job_id
            item, duplicate_item = register_upload(c, session, result, options)
            results.append({"upload_item": item, "file": result["file"], "job_id": job_id, "job_status": job_status, "file_reused": bool(result.get("duplicate")), "item_reused": duplicate_item})
        statuses = {x["job_status"] for x in results if x["job_status"]}
        task_state = (
            "waiting_execution" if "等待执行" in statuses else
            "processing" if "正在执行" in statuses else
            "task_needs_attention" if statuses & {"执行失败", "等待审核"} else
            "already_processed" if "执行完成" in statuses else None
        )
        return {
            "session_id": session["id"],
            "items": results,
            "processing_status": task_state or ("archived_waiting_confirmation" if processing == "confirm" else "archived_only"),
            "ai_invoked": False,
        }


@app.get("/api/study-uploads")
def study_uploads():
    with tx(False) as c:
        return list_uploads(c)


@app.post("/api/study-regions")
def study_region(d: dict):
    with tx() as c:
        return add_region(c, d)


@app.get("/api/reviews/today")
def reviews_today():
    with tx(False) as c:
        return today_session(c)


@app.post("/api/reviews/generate")
def reviews_generate(d: dict):
    with tx() as c:
        return generate_reviews(c, d.get("day"), d.get("budget_minutes", 75))


@app.post("/api/reviews/budget")
def reviews_budget(d: dict):
    with tx() as c:
        return set_review_budget(c, d["session_id"], d["budget_minutes"])


@app.post("/api/reviews/items/{item_id}/event")
def reviews_event(item_id: str, d: dict):
    with tx() as c:
        return review_event(c, item_id, d.get("action", ""), d)


@app.post("/api/reviews/items/{item_id}/defer")
def reviews_defer(item_id: str, d: dict):
    with tx() as c:
        return defer_review(c, item_id, d.get("until"))


@app.post("/api/reviews/items/{item_id}/self-assess")
def reviews_self_assess(item_id: str, d: dict):
    with tx() as c:
        return self_assess(c, item_id, d)


@app.post("/api/reviews/items/{item_id}/submit")
def reviews_submit(item_id: str, d: dict):
    with tx() as c:
        return strict_submit(c, item_id, d)


@app.post("/api/backup")
def save():
    return {"name": backup()}


@app.post("/api/{action}")
def action(action: str, d: dict):
    with tx() as c:
        if action in ("permissions", "queue", "clarify"):
            return local_action(c, action, d)
        if action == "log":
            log(c, d)
        elif action == "node":
            return {"id": add_node(c, d)}
        elif action == "edge":
            link(c, **d)
        elif action == "settings":
            check(
                d.keys() == DEFAULT.keys()
                and date.fromisoformat(d["target"]) > date.fromisoformat(d["start"]),
                "请核对备考日期",
            )
            check(
                d["weights"].keys() == WEIGHTS.keys()
                and all(0 <= v <= 100 for v in d["weights"].values()),
                "权重有误",
            )
            c.execute("update settings set data=?", (dump(d),))
            audit(c, "配置", d)
        elif action == "job":
            t = d["type"]
            if t in ("generate_exam", "generate_variants"):
                return {"job": plan(c, d["config"], t)}
            check(
                t
                in [
                    "analyze_questions",
                    "generate_report",
                    "update_mastery",
                    "verify_questions",
                ],
                "请选择相应资料或答卷上传",
            )
            ids = d.get("ids", [])
            check(t == "generate_report" or ids, "请先选择题目")
            for i in ids:
                check(question(c, i)["due"], "草稿不可用")
            return {
                "job": enqueue(
                    c, t, query={"ids": ids, "instruction": d.get("instruction", "")}
                )
            }
        else:
            raise ValueError("操作无效")
        return {"ok": True}


app.mount(
    "/", StaticFiles(directory=str(BASE / "Frontend/dist"), html=True, check_dir=False)
)
