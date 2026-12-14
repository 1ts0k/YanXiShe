import time
import uuid
from Backend.store import (
    WAIT,
    RUN,
    DONE,
    REVIEW,
    FAIL,
    check,
    audit,
    job,
    one,
    rows,
    transition,
    now,
    dump,
    tx,
)

CANCEL = "已取消"
INTERRUPT = "已中断"
STATUS = {
    WAIT: "pending",
    RUN: "running",
    DONE: "completed",
    FAIL: "failed",
    REVIEW: "awaiting_review",
    CANCEL: "cancelled",
    INTERRUPT: "interrupted",
    "等待授权": "awaiting_approval",
}
LEASE = 60


def service(c, name, detail):
    c.execute(
        "insert or replace into services values(?,?,?)",
        (name, time.time(), dump(detail)),
    )


def recover(c):
    for r in rows(
        c,
        "select job_id from dispatch join jobs on jobs.id=job_id where worker_id is not null and heartbeat_at<? and status=?",
        time.time() - LEASE,
        RUN,
    ):
        finish(c, r["job_id"], INTERRUPT, "LEASE_EXPIRED")


def finish(c, jid, state, code):
    c.execute("update jobs set status=?,error=? where id=?", (state, code, jid))
    c.execute(
        "update dispatch set worker_id=null,heartbeat_at=null,stage=null,error_code=?,finished_at=? where job_id=?",
        (code, now(), jid),
    )
    audit(c, "任务", jid)
    audit(c, state, jid)


def control(c, jid, action):
    recover(c)
    j = job(c, jid)
    d = one(c, "select * from dispatch where job_id=?", jid)
    if action == "cancel":
        if j["status"] == CANCEL:
            return
        check(
            j["status"] in (WAIT, "等待授权")
            or (j["status"] == RUN and d["worker_id"]),
            "不能取消",
        )
        finish(c, jid, CANCEL, "CANCELLED")
    elif action == "retry":
        if j["status"] == WAIT and d["retry_count"]:
            return
        check(j["status"] in (FAIL, INTERRUPT) and d["retry_count"] < 3, "不可重试")
        c.execute("update jobs set status=?,error='' where id=?", (WAIT, jid))
        c.execute(
            "update dispatch set retry_count=retry_count+1,completed_steps='[]',stage=null,started_at=null,finished_at=null,error_code=null where job_id=?",
            (jid,),
        )
        audit(c, "任务", jid)
        audit(c, "重试", jid)
    else:
        raise ValueError("无效操作")


def approve(c, jid):
    check(job(c, jid)["status"] == "等待授权", "状态冲突")
    c.execute("update jobs set status=? where id=?", (WAIT, jid))
    audit(c, "本机批准", jid)
    audit(c, "任务", jid)


def claim(require_approval=False):
    with tx() as c:
        recover(c)
        if require_approval:
            for row in rows(
                c,
                """select job_id from dispatch join jobs on jobs.id=job_id
                where status=? and origin in ('ChatGPT','schedule') and not exists
                (select 1 from audit where action='本机批准' and json_extract(detail,'$')=job_id)""",
                WAIT,
            ):
                c.execute(
                    "update jobs set status='等待授权' where id=?", (row["job_id"],)
                )
                audit(c, "任务", row["job_id"])
        if c.execute("select 1 from jobs where status=?", (RUN,)).fetchone():
            return
        r = c.execute(
            """select job_id,timeout from dispatch join jobs on jobs.id=job_id
            where status=? and origin in ('ChatGPT','schedule') order by priority desc,jobs.rowid limit 1""",
            (WAIT,),
        ).fetchone()
        if not r:
            return
        jid, timeout = r
        wid = uuid.uuid4().hex
        transition(c, jid, RUN)
        c.execute(
            "update dispatch set worker_id=?,heartbeat_at=?,stage='preparing' where job_id=?",
            (wid, time.time(), jid),
        )
        return jid, wid, timeout


def owned(c, jid, wid):
    return c.execute(
        "select 1 from dispatch where job_id=? and worker_id=? and heartbeat_at>=?",
        (jid, wid, time.time() - LEASE),
    ).fetchone()


def heartbeat(jid, wid, stage=None, step=None):
    with tx() as c:
        if not owned(c, jid, wid):
            raise RuntimeError("LEASE_LOST")
        c.execute(
            "update dispatch set heartbeat_at=?,stage=coalesce(?,stage) where job_id=?",
            (time.time(), stage, jid),
        )
        if step:
            c.execute(
                "update dispatch set completed_steps=json_insert(completed_steps,'$[#]',?) where job_id=?",
                (step, jid),
            )
        service(c, "worker", {"job_id": jid})
