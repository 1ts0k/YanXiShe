import json
from datetime import date, timedelta

from pydantic import Field

from Backend.bank import MODES, Model, draft, ingest, link, node, question, verify
from Backend.store import (
    DONE,
    REVIEW,
    RUN,
    atomic,
    audit,
    check,
    dump,
    job,
    one,
    path,
    rows,
    transition,
)

ERRORS = "概念错误 知识遗忘 定理适用条件错误 公式使用错误 解题思路错误 逻辑推理错误 计算错误 审题错误 分类讨论不完整 解题超时 表达不严谨".split()
GAPS = [0, 1, 3, 7, 14, 30, 60, 90]


class Mark(Model):
    id: str
    score: float = Field(ge=0)
    seconds: int = Field(gt=0)
    independent: bool
    hint: bool
    viewed: bool
    timed: bool
    errors: list[str]
    steps: str = Field(min_length=1)
    feedback: str = Field(min_length=1)
    training: str = Field(min_length=1)
    card: str = Field(min_length=1)


def record(c, m, total, day, exam=None, mode=None):
    m = Mark.model_validate(m).model_dump()
    q = question(c, m["id"])
    check(
        0 <= m["score"] <= total and total > 0 and set(m["errors"]) <= set(ERRORS),
        "得分或错误类型无效",
    )
    check(m["score"] == total or m["errors"], "失分必须标注错误类型")
    check(
        (not q["last"] or day >= q["last"]) and date.fromisoformat(day) <= date.today(),
        "作答日期无效或早于上次作答",
    )
    prev = rows(
        c, "select detail from attempts where qid=? order by id desc limit 4", q["id"]
    )
    repeat = any(
        set(m["errors"]) & set(json.loads(a["detail"])["errors"]) for a in prev
    )
    mode = mode or q["mode"]
    full = m["score"] == total
    solo = m["independent"] and not m["viewed"] and not m["hint"]
    fluent = full and solo and m["timed"] and m["seconds"] <= q["minutes"] * 60
    novel = not prev and q["source"] != "原始题目" and mode != "原题复现"

    def gap(last):
        return (
            (date.fromisoformat(day) - date.fromisoformat(last)).days if last else None
        )

    def assess(last, level):
        if m["viewed"] or not full:
            return 1, "查看答案或未得满分"
        if not solo:
            return 2, "需要协助"
        if (
            fluent
            and (gap(last) or 0) >= 7
            and q["comprehensive"]
            and q["difficulty"] >= 3
            and (level or 0) >= 3
        ):
            return 5, "间隔至少七天后熟练完成综合题"
        if novel and fluent:
            return 4, "首次独立限时完成陌生变式"
        if fluent and (level or 0) >= 4:
            return level, "熟练完成，保留以往证据"
        return 3, "独立完成" + ("，需提升速度或限时复测" if not fluent else "")

    main = node(c, q["topic_id"])
    level, why = assess(q["last"] or main["last"], q["level"] or main["level"])
    stage = (
        0
        if level <= 1
        else 1
        if not fluent
        else min(7, q["stage"] + (3 if novel else 2 if q["stage"] == 0 else 1))
    )
    if repeat:
        stage = 0
    due = (date.fromisoformat(day) + timedelta(days=GAPS[stage])).isoformat()
    action = (
        "同错专项训练"
        if repeat
        else "安排陌生变式"
        if fluent and mode == MODES[0]
        else "间隔复测"
        if fluent
        else "订正后重做"
    )
    m.update(
        correct=full,
        difficulty=q["difficulty"],
        gap=gap(q["last"]),
        mode=mode,
        action=action,
        reason=why,
        level=level,
        due=due,
    )
    aid = c.execute(
        "insert into attempts(qid,exam,day,score,total,detail) values(?,?,?,?,?,?)",
        (q["id"], exam, day, m["score"], total, dump(m)),
    ).lastrowid

    def change(target, before, after, reason):
        c.execute(
            "insert into changes(attempt,target,before,after,reason) values(?,?,?,?,?)",
            (aid, target, before, after, reason),
        )

    change(q["id"], q["level"], level, why)
    c.execute(
        "update questions set level=?,last=?,due=?,stage=? where id=?",
        (level, day, due, stage, q["id"]),
    )
    for nid in set([q["topic_id"], *q["secondary"]]):
        n = node(c, nid)
        nl, reason = assess(n["last"], n["level"])
        change("K" + str(nid), n["level"], nl, reason)
        c.execute("update nodes set level=?,last=? where id=?", (nl, day, nid))
    audit(c, "作答", aid)
    return m


def grade(c, j, d):
    eid = j["query"]["exam"]
    e = one(c, "select * from exams where id=?", eid)
    check(e["status"] == "待批改", "交卷状态错误")
    items = json.loads(e["items"])
    marks = {m["id"]: m for m in d["marks"]}
    check(
        len(items) == len(marks) == len(d["marks"])
        and set(marks) == {i["id"] for i in items},
        "批改未完整覆盖",
    )
    day = (
        j["query"]["day"]
        or one(c, "select created from files where id=?", e["answer"])["created"][:10]
    )
    result = []
    buckets = {}
    for i in items:
        m = record(c, marks[i["id"]], i["points"], day, eid, i["mode"])
        result.append(m)
        q = question(c, i["id"])
        tags = [
            i["age"] + "知识",
            *[node(c, n)["name"] for n in [q["topic_id"], *q["secondary"]]],
        ]
        if i["mode"] != MODES[0]:
            tags.append("陌生变式")
        for t in set(tags):
            b = buckets.setdefault(t, [0, 0])
            b[0] += m["score"]
            b[1] += i["points"]
    report = {
        "marks": result,
        "buckets": buckets,
        "seconds": sum(m["seconds"] for m in result),
    }
    score = sum(m["score"] for m in result)
    c.execute(
        "update exams set score=?,report=?,status='已批改' where id=?",
        (score, dump(report), eid),
    )
    atomic(path("Reports/" + eid + ".json"), report)
    path("Answers/" + eid + "-cards.md").write_text(
        "\n\n".join("## " + m["id"] + "\n" + m["card"] for m in result), encoding="utf8"
    )
    audit(c, "批改", eid)
    return report


def process(c, jid, d):
    j = job(c, jid)
    check(j["status"] == RUN, "请先领取，已完成任务不可重复提交")
    t = j["type"]
    if d.get("uncertain"):
        transition(c, jid, REVIEW, d, str(d["uncertain"]))
        return REVIEW
    result = d
    if t == "import_pdf":
        result = {**d, **ingest(c, j, d)}
    elif t in ["generate_exam", "generate_variants"]:
        result = draft(c, j, d)
    elif t == "verify_questions":
        if not verify(c, j, d):
            transition(c, jid, REVIEW, d, "存在未解决的验证问题")
            return REVIEW
    elif t == "grade_exam":
        result = grade(c, j, d)
    elif t == "update_mastery":
        check(d["mark"]["id"] in j["query"]["ids"], "题号不符")
        result = record(c, d["mark"], d["total"], d["day"])
    elif t in ["analyze_questions", "generate_report"]:
        check(d["text"].strip(), "缺少分析")
        for e in d.get("edges", []):
            link(c, **e)
        for pair in d.get("pairs", []):
            a, b = pair
            for x, y in [(a, b), (b, a)]:
                q = question(c, x)
                if y not in q["related"]:
                    c.execute(
                        "update questions set data=json_insert(data,'$.related[#]',?) where id=?",
                        (y, x),
                    )
        atomic(path("Reports/" + jid + ".json"), d)
    transition(c, jid, DONE, result)
    return result


def context(c, jid):
    j = job(c, jid)
    q = j["query"]
    ids = q.get("ids", q.get("pool", []))
    out = {
        "job": j,
        "nodes": rows(c, "select * from nodes"),
        "edges": rows(c, "select * from edges"),
        "notes": rows(c, "select * from notes"),
        "logs": rows(c, "select * from logs order by day desc limit 20"),
    }
    if q.get("exam"):
        e = one(c, "select * from exams where id=?", q["exam"])
        out["exam"] = json.loads(e["items"])
        ids = [i["id"] for i in out["exam"]]
    if j["type"] == "import_pdf":
        out["catalog"] = rows(
            c,
            "select id,subject,chapter,topic,json_extract(data,'$.body') as body from questions where due is not null",
        )
    if j["type"] == "generate_report":
        out["grades"] = rows(
            c, "select config,score,created,report from exams where score is not null"
        )
    out["questions"] = []
    for i in ids:
        item = question(c, i)
        if j["type"] == "verify_questions":
            item = {
                k: item[k]
                for k in [
                    "id",
                    "body",
                    "pictures",
                    "minutes",
                    "difficulty",
                    "topic",
                    "chapter",
                ]
            }
        else:
            item["attempts"] = rows(c, "select * from attempts where qid=?", i)
            item["origins"] = rows(
                c,
                "select * from origins join files on files.id=origins.file where qid=?",
                i,
            )
        out["questions"].append(item)
    return out
