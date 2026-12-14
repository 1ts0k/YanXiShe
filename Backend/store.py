import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import ExitStack, closing, contextmanager
from datetime import date, datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
SCHEMA_VERSION = 6


def root():
    return Path(os.getenv("STUDY_HOME", BASE)).resolve()


def dbpath():
    return path("Database/study.sqlite3")


def path(rel):
    base = root()
    p = base / rel
    check(p.is_relative_to(base) and ".." not in p.parts, "非法路径")
    for part in [p, *p.parents]:
        if part == base:
            break
        check(not part.is_symlink() and not part.is_junction(), "不允许链接")
    p = p.resolve()
    check(p.is_relative_to(root()), "非法路径")
    return p


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def now():
    return datetime.now().isoformat(timespec="seconds")


def today():
    return date.today().isoformat()


def dump(v):
    return json.dumps(v, ensure_ascii=False, allow_nan=False)


def atomic(p, data):
    p.parent.mkdir(exist_ok=True, parents=True)
    tmp = p.with_name(uuid.uuid4().hex + ".tmp")
    f = tmp.open("x", encoding="utf8")
    try:
        with f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
        tmp.replace(p)
    finally:
        tmp.unlink(missing_ok=True)


def rows(c, sql, *args):
    return [dict(r) for r in c.execute(sql, args)]


def one(c, sql, *args):
    r = c.execute(sql, args).fetchone()
    check(r is not None, "未找到对应记录")
    return dict(r)


def audit(c, action, detail):
    c.execute(
        "insert into audit(created,action,detail) values(?,?,?)",
        (now(), action, dump(detail)),
    )


def settings(c):
    return json.loads(one(c, "select data from settings where id=1")["data"])


SUB = {
    "HM": "高等数学",
    "LA": "线性代数",
    "PT": "概率论与数理统计",
    "SS": "信号与系统",
    "EN": "英语",
    "PO": "政治",
}
WEIGHTS = {
    "薄弱": 25,
    "错误": 17,
    "间隔": 16,
    "近期": 10,
    "重要": 10,
    "高频": 7,
    "跨章": 7,
    "覆盖不足": 8,
}
DEFAULT = {
    "start": "2026-12-14",
    "target": "2027-12-25",
    "tentative": True,
    "politics": False,
    "school": "",
    "outline": "",
    "weights": WEIGHTS,
    "model": "",
    "paper": "",
}
TYPES = "import_pdf analyze_questions generate_exam generate_variants verify_questions grade_exam update_mastery generate_report".split()
WAIT, RUN, REVIEW, DONE, FAIL = "等待执行 正在执行 等待审核 执行完成 执行失败".split()


class _Connection(sqlite3.Connection):
    archive_rollback: ExitStack


def connect():
    c = sqlite3.connect(dbpath(), timeout=30, factory=_Connection)
    c.row_factory = sqlite3.Row
    c.execute("pragma foreign_keys=on")
    return c


@contextmanager
def tx(write=True):
    with closing(connect()) as c:
        c.execute("begin immediate" if write else "begin")
        offset = c.execute("select coalesce(max(id),0) from audit").fetchone()[0]
        # Keep new files only after COMMIT. A later mirror failure must not
        # invalidate the archive referenced by committed rows.
        with ExitStack() as rollback:
            c.archive_rollback = rollback
            yield c
            c.commit()
            rollback.pop_all()
        if write:
            for a in rows(
                c,
                "select distinct detail from audit where id>? and action='任务'",
                offset,
            ):
                mirror(c, json.loads(a["detail"]))


def init():
    for d in "Database Inbox/ChatGPT Jobs/Workspaces Config Sources Questions Exams/Weekly Exams/Monthly Exams/Special Answers Reports Jobs Backups".split():
        path(d).mkdir(parents=True, exist_ok=True)
    with closing(connect()) as c:
        v = c.execute("pragma user_version").fetchone()[0]
        check(v <= SCHEMA_VERSION, "数据版本高于程序版本")
        if v == 0:
            c.executescript((BASE / "Backend/schema.sql").read_text(encoding="utf8"))
        if v == 1:
            with closing(
                sqlite3.connect(
                    path("Backups") / ("before-v2-" + uuid.uuid4().hex + ".sqlite3")
                )
            ) as save:
                c.backup(save)
        if v < 2:
            c.executescript((BASE / "Backend/v2.sql").read_text(encoding="utf8"))
        if v < 3:
            if v:
                backup("before-v3")
            c.executescript((BASE / "Backend/v3.sql").read_text(encoding="utf8"))
        if v < 4:
            if v:
                backup("before-v4")
            c.executescript((BASE / "Backend/v4.sql").read_text(encoding="utf8"))
        if v < 5:
            if v:
                backup("before-v5")
            c.executescript((BASE / "Backend/v5.sql").read_text(encoding="utf8"))
        if v < 6:
            if v:
                backup("before-v6")
            c.executescript((BASE / "Backend/v6.sql").read_text(encoding="utf8"))
        c.execute("insert or ignore into settings values(1,?)", (dump(DEFAULT),))
        c.commit()
        for j in rows(c, "select id from jobs"):
            mirror(c, j["id"])
    daily_backup()


def backup(label="manual"):
    name = f"{label}-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:5]}.sqlite3"
    out = path("Backups") / name
    with closing(connect()) as c, closing(sqlite3.connect(out)) as b:
        c.backup(b)
        check(b.execute("pragma integrity_check").fetchone()[0] == "ok", "备份检查失败")
    with tx() as c:
        audit(c, "备份", name)
    return name


def daily_backup():
    if not list(path("Backups").glob(f"auto-{date.today():%Y%m%d}*.sqlite3")):
        backup("auto")


def restore(name):
    check(
        Path(name).name == name and name.endswith(".sqlite3"),
        "仅接受 Backups 内的数据库文件名",
    )
    p = path("Backups/" + name)
    check(p.is_file(), "备份不存在")
    with closing(sqlite3.connect(p)) as b:
        version = b.execute("pragma user_version").fetchone()[0]
        check(
            b.execute("pragma integrity_check").fetchone()[0] == "ok"
            and 1 <= version <= SCHEMA_VERSION,
            "备份损坏或版本不兼容",
        )
        actual_tables = {
            r[0] for r in b.execute("select name from sqlite_master where type='table'")
        }
        expected_tables = set(
            "settings files logs nodes edges questions origins jobs exams attempts changes audit".split()
        )
        if version >= 2:
            expected_tables.add("notes")
        if version >= 3:
            expected_tables.update("dispatch receipts daily_reports bridge_audit services grants".split())
        if version >= 4:
            expected_tables |= set(
                "review_sessions review_items review_session_items review_events review_submissions".split()
            )
        if version >= 5:
            expected_tables |= set(
                "upload_sessions upload_items question_versions study_attempts attempt_revisions correction_records document_regions answer_versions".split()
            )
        if version >= 6:
            check(
                "request_fingerprint" in {r[1] for r in b.execute("pragma table_info(upload_sessions)")},
                "数据库结构不匹配",
            )
        check(actual_tables >= expected_tables, "数据库结构不匹配")
        check(not b.execute("pragma foreign_key_check").fetchone(), "备份损坏或版本不兼容")
        backup("before-restore")
        with closing(connect()) as c:
            b.backup(c)
    for f in path("Jobs").glob("J-*.json"):
        f.rename(path("Backups") / (uuid.uuid4().hex + "-" + f.name))
    init()
    with tx() as c:
        audit(c, "恢复", name)


def job(c, jid):
    j = one(c, "select * from jobs where id=?", jid)
    for k in ("inputs", "query", "config", "result"):
        j[k] = json.loads(j[k])
    return j


def mirror(c, jid):
    atomic(path("Jobs/" + jid + ".json"), job(c, jid))


def enqueue(c, kind, inputs=None, query=None, config=None):
    check(kind in TYPES, "任务类型无效")
    jid = "J-" + uuid.uuid4().hex[:16]
    c.execute(
        "insert into jobs values(?,?,?,?,?,?,?,?,?)",
        (
            jid,
            kind,
            dump(inputs or []),
            dump(query or {}),
            dump(config or {}),
            now(),
            WAIT,
            "null",
            "",
        ),
    )
    audit(c, "任务", jid)
    return jid


def transition(c, jid, status, result=None, error=""):
    old = job(c, jid)
    valid = {WAIT: [RUN], RUN: [REVIEW, FAIL, DONE], REVIEW: [RUN], FAIL: [RUN]}
    check(status in valid.get(old["status"], []), "任务状态冲突或已完成")
    c.execute(
        "update jobs set status=?,result=?,error=? where id=?",
        (status, dump(result if result is not None else old["result"]), error, jid),
    )
    audit(c, "任务", jid)
    c.execute(
        """update dispatch set stage=NULL,
        started_at=case when ?=? then ? else started_at end,
        finished_at=case when ?=? then null else ? end,
        worker_id=NULL,heartbeat_at=NULL,error_code=NULL where job_id=?""",
        (status, RUN, now(), status, RUN, now(), jid),
    )
    audit(c, status, jid)


def _write_new(c, target, content):
    with target.open("xb") as f:
        c.archive_rollback.callback(target.unlink, missing_ok=True)
        f.write(content)


def archive(
    c,
    name,
    data,
    exam=None,
    day=None,
    *,
    review_item=None,
    inbox=False,
    auto=True,
    subject=None,
    document_type=None,
    render=None,
):
    import pymupdf as fitz

    check(0 < len(data) <= 150 * 1024**2, "文件为空或超过 150 MB")
    digest = hashlib.sha256(data).hexdigest()
    check(not (exam and review_item), "答卷只能绑定一种训练用途")
    if not exam and not review_item:
        check(
            not c.execute("select 1 from exams where answer=?", (digest,)).fetchone(),
            "答卷不可改为学习资料",
        )
    if exam:
        e = one(c, "select * from exams where id=?", exam)
        check(e["status"] == "待作答", "该试卷已交卷")
    if review_item:
        item = one(c, "select * from review_items where id=?", review_item)
        check(item["status"] in ("作答中", "待批改"), "复习任务当前不能接收答卷")
        submission = one(c, "select * from review_submissions where item_id=?", review_item)
        check(submission["mode"] == "严格作答", "仅严格作答可绑定答卷")
        check(not submission["file_id"] or submission["file_id"] == digest, "已有答卷原件已绑定，请通过新修订流程补交")
    if not exam and not review_item and c.execute(
        "select 1 from jobs where type='import_pdf' and json_extract(query,'$.file')=?",
        (digest,),
    ).fetchone():
        return {"duplicate": True, "file": digest}
    try:
        doc = fitz.open(stream=render or data)
    except Exception as exc:
        raise ValueError("无法打开文件，请选择 PDF、PNG 或 JPEG") from exc
    with doc:
        check(
            not doc.needs_pass and 0 < len(doc) <= 800,
            "请解除密码或拆分为不超过 800 页的资料",
        )
        ext = (
            "pdf"
            if doc.is_pdf
            else "png"
            if data.startswith(b"\x89PNG")
            else "jpg"
            if data.startswith(b"\xff\xd8")
            else ""
        )
        if render is not None:
            ext = Path(name).suffix.lower()[1:]
            check(ext in ("txt", "md", "heic"), "转换格式错误")
        check(ext, "仅支持 PDF、PNG 和 JPEG")
        folder = (
            "Answers/" + digest if exam else
            "Answers/Review/" + review_item + "/" + digest if review_item else
            "Sources/" + digest
        )
        if inbox:
            folder = "Inbox/ChatGPT/" + digest
        existing = c.execute("select path from files where id=?", (digest,)).fetchone()
        if existing:
            folder = Path(existing["path"]).parent.as_posix()
        dest = path(folder)
        if not dest.exists():
            dest.mkdir(parents=True)
            c.archive_rollback.callback(dest.rmdir)
        original = path(existing["path"] if existing else folder + "/original." + ext)
        if not original.exists():
            _write_new(c, original, data)
        check(
            hashlib.sha256(original.read_bytes()).hexdigest() == digest, "归档校验失败"
        )
        index = []
        index_path = path(folder + "/index.json")
        has_index = index_path.exists()
        if has_index:
            saved = json.loads(index_path.read_text(encoding="utf8"))
            check(isinstance(saved, list) and len(saved) == len(doc), "已有归档索引异常，请人工核查")
        for i, page in enumerate(doc, 1):
            preview = path(folder + f"/{i}.png")
            w, h = page.rect.width, page.rect.height
            if not preview.exists():
                zoom = min(2.5, 1900 / max(w, h))
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csRGB)
                _write_new(c, preview, pix.tobytes("png"))
            if not has_index:
                index.append({"page": i, "size": [w, h], "blocks": page.get_text("blocks")})
        if not has_index:
            _write_new(c, index_path, dump(index).encode("utf8"))
        rel = original.relative_to(root()).as_posix()
        if not existing:
            c.execute(
                "insert into files values(?,?,?,?,?)",
                (digest, Path(name).name, rel, len(doc), now()),
            )
    if day:
        date.fromisoformat(day)
    if inbox:
        c.execute(
            "insert or ignore into receipts values(?,?,?,?,?,?)",
            (digest, day, subject, document_type, exam, now()),
        )
    jid = (
        enqueue(
            c,
            "grade_exam" if exam else "import_pdf",
            [rel, folder + "/index.json"],
            {
                "file": digest,
                "exam": exam,
                "day": day,
                "subject": subject,
                "document_type": document_type,
            },
        )
        if auto and not review_item
        else None
    )
    if inbox and jid:
        c.execute("update dispatch set origin='ChatGPT' where job_id=?", (jid,))
    if exam:
        c.execute(
            "update exams set status='待批改',answer=? where id=?", (digest, exam)
        )
    if review_item:
        c.execute(
            "update review_submissions set file_id=?,status='待批改' where item_id=?",
            (digest, review_item),
        )
        audit(c, "复习答卷归档", [review_item, digest])
    audit(c, "归档", [digest, jid])
    return {"file": digest, "job": jid}
