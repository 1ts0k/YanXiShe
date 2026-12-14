import asyncio
import json
import re
import sqlite3
from contextlib import asynccontextmanager
from datetime import date, timedelta
from urllib.parse import urlsplit

from fastapi import FastAPI, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from Backend.bank import MODES, REL, add_node, expand, link, log, plan, question
from Backend.learning import ERRORS
from StudyMCP.local import dashboard, diagnose, local_action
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
def upload(file: UploadFile, exam: str = Form(""), day: str = Form("")):
    with tx() as c:
        return archive(
            c,
            file.filename,
            file.file.read(150 * 1024**2 + 1),
            exam or None,
            day or None,
        )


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
