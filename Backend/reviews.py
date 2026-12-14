"""Persistent local question-review queue, separate from formal exam state."""

import json
import uuid
from datetime import date, datetime, timedelta

from Backend.bank import expand, question
from Backend.store import audit, check, dump, now, one, rows, today

ACTIVE = ("待复习", "待安排", "作答中", "待批改", "待人工确认", "已延期")
ASSESSMENTS = {
    "完全不会": 0,
    "需要提示": 1,
    "独立完成但不熟练": 3,
    "熟练完成": 7,
}


def _locked_ids(c):
    locked = set()
    for row in rows(c, "select items from exams where status!='已批改'"):
        try:
            locked.update(item["id"] for item in json.loads(row["items"]))
        except (TypeError, ValueError, KeyError):
            continue
    return locked


def _priority(c, q, day):
    due_days = max(0, (date.fromisoformat(day) - date.fromisoformat(q["due"])).days)
    level = q["level"]
    mastery_risk = 2.5 if level is None else max(0, 5 - level) * 1.25
    node = c.execute("select importance from nodes where id=?", (q["topic"],)).fetchone()
    importance = float(node[0]) if node else 0.5
    attempts = c.execute(
        "select count(*),coalesce(sum(score<total),0) from attempts where qid=?",
        (q["id"],),
    ).fetchone()
    repeats = min(3, int(attempts[1] or 0))
    return round(due_days * 2 + mastery_risk + importance * 4 + repeats * 2, 4)


def generate(c, day=None, budget_minutes=75):
    day = day or today()
    date.fromisoformat(day)
    check(day <= today(), "不能为未来日期生成复习队列")
    budget_minutes = int(budget_minutes)
    check(1 <= budget_minutes <= 600, "每日复习预算须为 1 至 600 分钟")
    session = c.execute("select * from review_sessions where day=?", (day,)).fetchone()
    if session:
        return get_session(c, session["id"])

    sid = "RS-" + uuid.uuid4().hex[:16]
    stamp = now()
    c.execute(
        "insert into review_sessions(id,day,budget_minutes,created_at,updated_at) values(?,?,?,?,?)",
        (sid, day, budget_minutes, stamp, stamp),
    )
    locked = _locked_ids(c)
    eligible = rows(
        c,
        "select * from review_items where status in ('待复习','待安排','已延期') and due_at<=? and (deferred_until is null or deferred_until<=?) order by due_at,id",
        day,
        day,
    )
    active_qids = {
        x["qid"]
        for x in rows(
            c,
            "select qid from review_items where status in ('待复习','待安排','作答中','待批改','待人工确认','已延期')",
        )
    }
    active_qids.update(
        x["qid"]
        for x in rows(
            c,
            """select distinct i.qid from review_items i join review_events e on e.item_id=i.id
               where i.status='已完成' and substr(e.event_at,1,10)=?
               and e.event_type in ('self_assessment','strict_submission')""",
            day,
        )
    )
    due_questions = rows(
        c,
        "select * from questions where due is not null and due<=? order by due,id",
        day,
    )
    for raw in due_questions:
        if raw["id"] in locked or raw["id"] in active_qids:
            continue
        q = expand(dict(raw))
        key = q["id"] + "|" + q["due"] + "|原题复测"
        if c.execute("select 1 from review_items where idempotency_key=?", (key,)).fetchone():
            continue
        wrong = c.execute(
            "select 1 from attempts where qid=? and score<total limit 1", (q["id"],)
        ).fetchone()
        item_id = "RI-" + uuid.uuid4().hex[:16]
        c.execute(
            """insert into review_items(id,qid,task_type,due_at,priority,estimate_minutes,created_at,idempotency_key)
               values(?,?,?,?,?,?,?,?)""",
            (
                item_id,
                q["id"],
                "错题订正" if wrong else "原题复测",
                q["due"],
                _priority(c, raw, day),
                max(1, int(q.get("minutes") or 1)),
                stamp,
                key,
            ),
        )
        eligible.append(one(c, "select * from review_items where id=?", item_id))
        active_qids.add(q["id"])

    eligible = [x for x in eligible if x["qid"] not in locked]
    eligible.sort(key=lambda x: (-x["priority"], x["due_at"], x["qid"], x["id"]))
    remaining = budget_minutes
    for position, item in enumerate(eligible, 1):
        scheduled = item["estimate_minutes"] <= remaining
        if scheduled:
            remaining -= item["estimate_minutes"]
        c.execute(
            "insert or ignore into review_session_items(session_id,item_id,position,scheduled) values(?,?,?,?)",
            (sid, item["id"], position, int(scheduled)),
        )
        if item["status"] == "已延期":
            c.execute("update review_items set status='待复习' where id=?", (item["id"],))
        if not scheduled and item["status"] == "待复习":
            c.execute("update review_items set status='待安排' where id=?", (item["id"],))
        if scheduled and item["status"] == "待安排":
            c.execute("update review_items set status='待复习' where id=?", (item["id"],))
    audit(c, "生成每日复习", {"session": sid, "day": day, "items": len(eligible)})
    return get_session(c, sid)


def get_session(c, sid):
    s = one(c, "select * from review_sessions where id=?", sid)
    result = []
    locked = _locked_ids(c)
    for item in rows(
        c,
        """select i.*,si.position,si.scheduled from review_session_items si
           join review_items i on i.id=si.item_id where si.session_id=? order by si.position""",
        sid,
    ):
        if item["status"] not in ("已取消",) and item["qid"] not in locked:
            q = question(c, item["qid"])
            elapsed = item["elapsed_seconds"]
            if item["timer_started_at"] is not None:
                elapsed += max(0, int(datetime.now().timestamp() - item["timer_started_at"]))
            result.append(
                {
                    "id": item["id"],
                    "qid": item["qid"],
                    "task_type": item["task_type"],
                    "status": item["status"],
                    "due_at": item["due_at"],
                    "priority": item["priority"],
                    "estimate_minutes": item["estimate_minutes"],
                    "elapsed_seconds": elapsed,
                    "timer_running": item["timer_started_at"] is not None,
                    "mode": item["mode"],
                    "requested_hint": bool(item["requested_hint"]),
                    "viewed_answer": bool(item["viewed_answer"]),
                    "position": item["position"],
                    "scheduled": bool(item["scheduled"]),
                    "question": {
                        "id": q["id"], "subject": q["subject"], "chapter": q["chapter"],
                        "topic": q["topic"], "body": q["body"], "pictures": q["pictures"],
                        "difficulty": q["difficulty"], "minutes": q["minutes"],
                    },
                }
            )
    scheduled = [x for x in result if x["scheduled"]]
    return {
        "id": s["id"], "day": s["day"], "budget_minutes": s["budget_minutes"],
        "items": result,
        "scheduled_count": len(scheduled),
        "waitlisted_count": len(result) - len(scheduled),
        "completed_count": sum(x["status"] == "已完成" for x in result),
        "pending_grade_count": sum(x["status"] in ("待批改", "待人工确认") for x in result),
        "estimated_minutes": sum(x["estimate_minutes"] for x in scheduled),
        "actual_seconds": sum(x["elapsed_seconds"] for x in result),
    }


def today_session(c):
    s = c.execute("select id from review_sessions where day=?", (today(),)).fetchone()
    return get_session(c, s["id"]) if s else None


def set_budget(c, session_id, budget_minutes):
    budget = int(budget_minutes)
    check(1 <= budget <= 600, "每日复习预算须为 1 至 600 分钟")
    session = one(c, "select * from review_sessions where id=?", session_id)
    entries = rows(
        c,
        """select i.*,si.position from review_session_items si join review_items i on i.id=si.item_id
           where si.session_id=? and i.status in ('待复习','待安排') order by i.priority desc,i.due_at,i.qid""",
        session_id,
    )
    started = c.execute(
        """select 1 from review_session_items si join review_items i on i.id=si.item_id
           where si.session_id=? and i.status in ('作答中','待批改','待人工确认','已完成') limit 1""",
        (session_id,),
    ).fetchone()
    check(not started, "已有复习任务开始或完成，今日预算不能再调整")
    remaining = budget
    for position, item in enumerate(entries, 1):
        scheduled = item["estimate_minutes"] <= remaining
        if scheduled:
            remaining -= item["estimate_minutes"]
        c.execute(
            "update review_session_items set position=?,scheduled=? where session_id=? and item_id=?",
            (position, int(scheduled), session_id, item["id"]),
        )
        c.execute(
            "update review_items set status=? where id=?",
            ("待复习" if scheduled else "待安排", item["id"]),
        )
    c.execute("update review_sessions set budget_minutes=?,updated_at=? where id=?", (budget, now(), session_id))
    audit(c, "调整复习预算", {"session": session_id, "budget": budget})
    return get_session(c, session_id)


def event(c, item_id, action, data=None):
    data = data or {}
    item = one(c, "select * from review_items where id=?", item_id)
    check(item["status"] not in ("已完成", "已取消", "待批改", "待人工确认"), "当前复习任务不可操作")
    stamp = now()
    ts = datetime.now().timestamp()
    if action == "start":
        mode = data.get("mode", "训练")
        check(mode in ("训练", "严格测试"), "模式无效")
        check(item["timer_started_at"] is None, "计时已在进行")
        check(
            c.execute(
                "select 1 from review_session_items where item_id=? and scheduled=1",
                (item_id,),
            ).fetchone(),
            "该项目超出今日预算，请先调整预算",
        )
        c.execute("update review_items set status='作答中',mode=?,timer_started_at=? where id=?", (mode, ts, item_id))
    elif action == "pause":
        check(item["timer_started_at"] is not None, "计时尚未开始")
        elapsed = item["elapsed_seconds"] + max(0, int(ts - item["timer_started_at"]))
        c.execute("update review_items set elapsed_seconds=?,timer_started_at=null where id=?", (elapsed, item_id))
    elif action == "request_hint":
        c.execute("update review_items set requested_hint=1 where id=?", (item_id,))
    elif action == "view_answer":
        check(item["mode"] != "严格测试", "严格测试提交或放弃前不可查看答案")
        q = question(c, item["qid"])
        c.execute("update review_items set viewed_answer=1 where id=?", (item_id,))
        c.execute("insert into review_events(item_id,event_type,event_at,detail) values(?,?,?,?)", (item_id, action, stamp, dump(data)))
        audit(c, "复习事件", [item_id, action])
        return {"answer": q["reference"] or q["solution"], "source": "原始答案" if q["reference"] else "补充解析"}
    else:
        raise ValueError("复习操作无效")
    c.execute("insert into review_events(item_id,event_type,event_at,detail) values(?,?,?,?)", (item_id, action, stamp, dump(data)))
    audit(c, "复习事件", [item_id, action])
    return {"ok": True}


def defer(c, item_id, until=None):
    item = one(c, "select * from review_items where id=?", item_id)
    check(item["status"] in ("待复习", "待安排", "作答中"), "当前任务不能延期")
    until = until or (date.fromisoformat(today()) + timedelta(days=1)).isoformat()
    date.fromisoformat(until)
    check(until > today(), "延期日期须晚于今天")
    elapsed = item["elapsed_seconds"]
    if item["timer_started_at"] is not None:
        elapsed += max(0, int(datetime.now().timestamp() - item["timer_started_at"]))
    c.execute("update review_items set status='已延期',deferred_until=?,elapsed_seconds=?,timer_started_at=null where id=?", (until, elapsed, item_id))
    c.execute("insert into review_events(item_id,event_type,event_at,detail) values(?,?,?,?)", (item_id, "defer", now(), dump({"until": until})))
    audit(c, "延期复习", {"item": item_id, "until": until})
    return {"ok": True, "status": "已延期", "until": until}


def self_assess(c, item_id, data):
    item = one(c, "select * from review_items where id=?", item_id)
    check(item["status"] in ("作答中", "待复习", "待安排"), "当前任务不能提交")
    check(item["mode"] != "严格测试", "严格测试需要提交解题过程")
    assessment = data.get("assessment")
    check(assessment in ASSESSMENTS, "自评选项无效")
    seconds = int(item["elapsed_seconds"])
    if item["timer_started_at"] is not None:
        seconds += max(0, int(datetime.now().timestamp() - item["timer_started_at"]))
    sid = "RSUB-" + uuid.uuid4().hex[:16]
    c.execute(
        """insert into review_submissions(id,item_id,mode,self_assessment,seconds,independent,hint_used,answer_viewed,status,created_at)
           values(?,?,'快速自评',?,?,?,?,?,'已记录',?)""",
        (sid, item_id, assessment, seconds, int(assessment in ("独立完成但不熟练", "熟练完成")), item["requested_hint"], item["viewed_answer"], now()),
    )
    next_due = (date.fromisoformat(today()) + timedelta(days=ASSESSMENTS[assessment])).isoformat()
    # A self-rating can move the next review conservatively, but never changes formal mastery.
    c.execute("update questions set due=? where id=?", (next_due, item["qid"]))
    c.execute("update review_items set status='已完成',elapsed_seconds=?,timer_started_at=null where id=?", (seconds, item_id))
    c.execute("insert into review_events(item_id,event_type,event_at,detail) values(?,?,?,?)", (item_id, "self_assessment", now(), dump({"assessment": assessment, "next_due": next_due})))
    audit(c, "快速复习自评", {"item": item_id, "assessment": assessment, "next_due": next_due})
    return {"submission_id": sid, "status": "已完成", "next_due": next_due, "mastery_changed": False}


def strict_submit(c, item_id, data):
    item = one(c, "select * from review_items where id=?", item_id)
    check(item["mode"] == "严格测试" and item["status"] == "作答中", "请先开始严格测试")
    text = str(data.get("answer_text", "")).strip()
    check(text, "请填写解题过程")
    seconds = item["elapsed_seconds"]
    if item["timer_started_at"] is not None:
        seconds += max(0, int(datetime.now().timestamp() - item["timer_started_at"]))
    sid = "RSUB-" + uuid.uuid4().hex[:16]
    c.execute(
        """insert into review_submissions(id,item_id,mode,answer_text,seconds,independent,hint_used,answer_viewed,status,created_at)
           values(?,?,'严格作答',?,?,?,?,?,'待批改',?)""",
        (sid, item_id, text, seconds, int(bool(data.get("independent", True))), item["requested_hint"], item["viewed_answer"], now()),
    )
    c.execute("update review_items set status='待批改',elapsed_seconds=?,timer_started_at=null where id=?", (seconds, item_id))
    c.execute("insert into review_events(item_id,event_type,event_at,detail) values(?,?,?,?)", (item_id, "strict_submission", now(), dump({"submission_id": sid})))
    audit(c, "严格复习提交", {"item": item_id, "submission": sid})
    return {"submission_id": sid, "status": "待批改", "seconds": seconds, "mastery_changed": False}
