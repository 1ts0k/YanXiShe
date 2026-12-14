import hashlib
import json
import re
import unicodedata
import uuid
from datetime import date, timedelta

from pydantic import BaseModel, ConfigDict, Field

from Backend.store import (
    SUB,
    WEIGHTS,
    audit,
    check,
    dump,
    enqueue,
    job,
    one,
    path,
    rows,
    settings,
    today,
)

MODES = "原题复现 数值变式 条件变式 逆向变式 参数变式 反例构造 多题融合 跨章节综合 AI原创".split()
REL = (
    "前置依赖 定义与定理 公式推导 等价 充分必要条件 共同解题方法 跨章节 易混淆".split()
)
VERIFIED = ["已人工或AI复核", "已程序验算", "已形式化验证"]


class Model(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, allow_inf_nan=False
    )


class Question(Model):
    subject: str
    chapter: str = Field(min_length=1)
    topic: str = Field(min_length=1)
    secondary: list[int] = []
    prerequisites: list[int] = []
    methods: list[int] = []
    kind: str = Field(min_length=1)
    body: str = Field(min_length=1)
    latex: list[str] = []
    pictures: list[str] = []
    reference: str = ""
    solution: str = ""
    handwriting: str = ""
    errors: list[str] = []
    difficulty: int = Field(ge=1, le=5)
    minutes: int = Field(gt=0)
    related: list[str] = []
    mode: str = "原题复现"
    purpose: str = ""
    rubric: str = ""
    comprehensive: bool = False


def node(c, nid):
    return one(c, "select * from nodes where id=?", nid)


def question(c, qid):
    q = one(c, "select * from questions where id=?", qid)
    return expand(q)


def expand(r):
    data = json.loads(r.pop("data"))
    return {**r, **data, "topic_id": r["topic"]}


def scope(subject):
    check(subject in [*SUB, "数学"], "科目有误")
    return ["HM", "LA", "PT"] if subject == "数学" else [subject]


def enabled(c, s):
    return s in SUB and (s != "PO" or settings(c)["politics"])


def add_node(c, n):
    s, ch, name = n["subject"], n["chapter"].strip(), n["name"].strip()
    check(enabled(c, s) and ch and name, "科目未启用或知识点为空")
    parent = n.get("parent")
    kind = n.get("kind", "知识点")
    check(
        kind in ("知识点", "子知识点", "解题方法", "定义", "公式", "定理"),
        "知识类型有误",
    )
    if parent:
        p = node(c, parent)
        check(p["chapter"] == ch and p["subject"] == s, "父节点不在本章")
    learned = n.get("learned")
    if learned:
        date.fromisoformat(learned)
        check(learned <= today(), "不能确认未来已学")
    weight = float(n.get("importance", 0.5))
    check(0 <= weight <= 1, "重要性范围 0 至 1")
    c.execute(
        """insert into nodes(subject,chapter,name,kind,parent,learned,importance,frequent)
    values(?,?,?,?,?,?,?,?) on conflict(subject,chapter,name) do update set
    learned=coalesce(nodes.learned,excluded.learned),importance=excluded.importance,frequent=excluded.frequent""",
        (s, ch, name, kind, parent, learned or None, weight, bool(n.get("frequent"))),
    )
    nid = one(
        c, "select id from nodes where subject=? and chapter=? and name=?", s, ch, name
    )["id"]
    audit(c, "知识点", nid)
    return nid


def link(c, a, b, relation):
    check(a != b and relation in REL, "无效关系")
    node(c, a)
    node(c, b)
    c.execute("insert or ignore into edges values(?,?,?)", (a, b, relation))
    audit(c, "关联", [a, b, relation])


def topic_ids(q):
    return list(
        dict.fromkeys(
            [q["topic_id"], *q["secondary"], *q["prerequisites"], *q["methods"]]
        )
    )


def fingerprint(s):
    return hashlib.sha256(
        re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip().encode()
    ).hexdigest()


def insert(c, data, day, origin=None):
    q = Question.model_validate(data).model_dump()
    s = q["subject"]
    check(enabled(c, s), "科目未启用")
    n = one(
        c,
        "select * from nodes where subject=? and chapter=? and name=?",
        s,
        q["chapter"],
        q["topic"],
    )
    for i in q["secondary"] + q["prerequisites"] + q["methods"]:
        node(c, i)
    for i in q["related"]:
        question(c, i)
    for pic in q["pictures"]:
        check(
            re.fullmatch(r"Questions/[a-zA-Z0-9_-]+\.png", pic) and path(pic).is_file(),
            "题图应存为 Questions/名称.png",
        )
    check(q["mode"] in MODES, "改编方式不支持")
    if origin:
        check(q["mode"] == MODES[0], "导入须保留原题")
        file, page, box = origin
        f = one(c, "select * from files where id=?", file)
        check(
            1 <= page <= f["pages"]
            and len(box) == 4
            and 0 <= box[0] < box[2] <= 1
            and 0 <= box[1] < box[3] <= 1,
            "页码或归一化区域错误",
        )
        source = "原始题目"
    else:
        source = (
            "AI原创题"
            if q["mode"] == MODES[-1]
            else "AI数值变式题"
            if q["mode"] == MODES[1]
            else "AI综合改编题"
            if q["mode"] in MODES[6:8]
            else "AI条件变式题"
        )
        check(not q["reference"] and not q["handwriting"], "AI 答案必须使用 solution")
    fp = fingerprint(
        s
        + " "
        + q["body"]
        + " "
        + " ".join(
            hashlib.sha256(path(p).read_bytes()).hexdigest() for p in q["pictures"]
        )
    )
    prev = c.execute("select id from questions where fingerprint=?", (fp,)).fetchone()
    if prev:
        check(origin, "题干重复，请引用已有题号或重新设计")
        qid = prev[0]
    else:
        qid = s + "-" + uuid.uuid4().hex[:12].upper()
        q.update(source=source, review="已审核")
        c.execute(
            "insert into questions(id,fingerprint,subject,chapter,topic,data,verification,first,due) values(?,?,?,?,?,?,?,?,?)",
            (
                qid,
                fp,
                s,
                q["chapter"],
                n["id"],
                dump(q),
                "待验证",
                day,
                day if origin else None,
            ),
        )
        audit(c, "收录题目", qid)
    if origin:
        c.execute(
            "insert or ignore into origins values(?,?,?,?)",
            (qid, file, page, dump(box)),
        )
    return qid


def log(c, d, file=None):
    day = d["day"]
    check(
        date.fromisoformat(day) <= date.today() and enabled(c, d["subject"]),
        "日期或科目有误",
    )
    m = int(d.get("minutes", 0))
    check(0 <= m <= 1440 and d["content"].strip(), "请填写学习内容及有效时长")
    for i in d.get("topics", []):
        node(c, i)
    c.execute(
        "insert into logs(day,subject,minutes,content,topics,file) values(?,?,?,?,?,?)",
        (day, d["subject"], m, d["content"], dump(d.get("topics", [])), file),
    )
    audit(c, "学习记录", [day, d["subject"], file])


def ingest(c, j, d):
    file = j["query"]["file"]
    day = d.get("day") or j["query"]["day"]
    check(day and date.fromisoformat(day) <= date.today(), "请核对学习日期")
    ids = [add_node(c, n) for n in d.get("nodes", [])]

    def resolve(i):
        if isinstance(i, str) and i.startswith("@"):
            idx = int(i[1:])
            check(0 <= idx < len(ids), "本次知识点序号越界")
            return ids[idx]
        return node(c, i)["id"]

    for note in d.get("notes", []):
        n = resolve(note["node"])
        p = note["page"]
        x, y, u, v = note["box"]
        check(
            0 <= x < u <= 1
            and 0 <= y < v <= 1
            and 1 <= p <= one(c, "select pages from files where id=?", file)["pages"],
            "笔记出处无效",
        )
        check(
            note["kind"] in ["定义", "公式", "定理", "推导", "方法", "笔记", "AI补充"]
            and note["content"].strip(),
            "笔记内容无效",
        )
        c.execute(
            "insert or ignore into notes(node,file,page,box,kind,content) values(?,?,?,?,?,?)",
            (n, file, p, dump(note["box"]), note["kind"], note["content"]),
        )
    for e in d.get("edges", []):
        link(c, resolve(e["a"]), resolve(e["b"]), e["relation"])
    qids = []
    for row in d.get("questions", []):
        q = row["question"]
        for k in ["secondary", "methods", "prerequisites"]:
            q[k] = [resolve(i) for i in q.get(k, [])]
        qids.append(insert(c, row["question"], day, (file, row["page"], row["box"])))
    for l in d.get("logs", []):
        l["topics"] = [resolve(i) for i in l.get("topics", [])]
        if not c.execute(
            "select 1 from logs where day=? and subject=? and content=? and minutes=?",
            (l.get("day", day), l["subject"], l["content"], l.get("minutes", 0)),
        ).fetchone():
            log(c, {"day": day, **l}, file)
    check(ids or qids or d.get("logs") or d.get("notes"), "识别结果为空，请转待审核")
    return {"ids": qids, "nodes": ids}


def ranked(c, subject, weights=None, limit=None):
    w = weights or settings(c)["weights"]
    out = []
    for n in rows(c, "select * from nodes where learned is not null"):
        if (
            n["subject"] not in scope(subject)
            or not enabled(c, n["subject"])
            or (limit and n["id"] not in limit)
        ):
            continue
        stats = one(
            c,
            """select count(*) as cnt,sum(a.score<a.total) as wrong from attempts a
          join questions q on q.id=a.qid where q.topic=?""",
            n["id"],
        )
        count = stats["cnt"]
        age = lambda day: (date.today() - date.fromisoformat(day)).days
        cross = c.execute(
            """select 1 from edges e join nodes n on n.id=case when a=? then b else a end
                          where (a=? or b=?) and n.chapter!=?""",
            (n["id"], n["id"], n["id"], n["chapter"]),
        ).fetchone()
        factors = [
            1 - n["level"] / 5 if n["level"] is not None else 0.5,
            (stats["wrong"] or 0) / max(count, 1),
            min(1, age(n["last"] or n["learned"]) / 30),
            max(0, 1 - age(n["learned"]) / 7),
            n["importance"],
            n["frequent"],
            int(bool(cross)),
            1 / (1 + count),
        ]
        parts = {k: round(float(w[k]) * f, 2) for k, f in zip(WEIGHTS, factors)}
        out.append({**n, "parts": parts, "priority": round(sum(parts.values()), 2)})
    return sorted(out, key=lambda n: -n["priority"])


class Plan(Model):
    subject: str
    category: str = "专项"
    count: int = Field(ge=1, le=100)
    minutes: int = Field(ge=1, le=360)
    total: int = Field(ge=1, le=1000)
    modes: list[str] = Field(min_length=1)
    topics: list[int] = []
    history: int = Field(default=30, ge=0, le=100)
    novel: int = Field(default=20, ge=0, le=100)
    difficulty: str = "均衡"
    weights: dict[str, float] = {}
    emphasis: dict[str, float] = {}
    scheduled: str = ""
    instruction: str = ""
    allow_cross_chapter: bool = True
    excluded_question_ids: list[str] = []
    question_ids: list[str] = []
    coverage: int = Field(default=1, ge=1)


def plan(c, d, kind="generate_exam"):
    conf = Plan.model_validate(d).model_dump()
    if conf["scheduled"]:
        scheduled = date.fromisoformat(conf["scheduled"])
        if conf["category"] in ("周测", "月测") and kind == "generate_exam":
            check(
                scheduled.weekday() == 6
                and (conf["category"] == "月测")
                == ((scheduled + timedelta(days=7)).month != scheduled.month),
                "请按周日安排周测，最后一个周日为月测",
            )
            check(conf["subject"] in ("数学", "SS"), "数学和信号分卷")
            check(
                not c.execute(
                    """select 1 from jobs where type='generate_exam' and status!='已取消'
              and json_extract(config,'$.category') in ('周测','月测') and json_extract(config,'$.scheduled')=?
              and json_extract(config,'$.subject')=?""",
                    (conf["scheduled"], conf["subject"]),
                ).fetchone(),
                "已有本场考试任务",
            )
    check(
        conf["category"] in ["周测", "月测", "专项"]
        and set(conf["modes"]) <= set(MODES),
        "类别或模式错误",
    )
    check(conf["category"] != "月测" or conf["minutes"] <= 180, "月测最长 180 分钟")
    check(conf["history"] + conf["novel"] <= 100, "比例合计超过 100%")
    w = conf["weights"] or settings(c)["weights"]
    check(
        w.keys() == WEIGHTS.keys() and all(0 <= v <= 100 for v in w.values()),
        "权重有误",
    )
    ns = ranked(c, conf["subject"], w, conf["topics"])
    allowed = [n["id"] for n in ns]
    check(ns and set(conf["topics"]) <= set(allowed), "请先确认已学知识范围")
    check(conf["coverage"] <= len(ns), "覆盖点数超过范围")
    for n in ns:
        factor = conf["emphasis"].get(str(n["id"]), 1)
        check(0 <= factor <= 10, "考点倍率应为 0 至 10")
        n["priority"] = round(n["priority"] * factor, 2)
    ns.sort(key=lambda n: -n["priority"])
    pool = [
        r["id"]
        for r in rows(
            c, "select id,topic from questions where due is not null order by due"
        )
        if r["topic"] in allowed
        and r["id"] not in conf["excluded_question_ids"]
        and (not conf["question_ids"] or r["id"] in conf["question_ids"])
    ]
    check(set(conf["question_ids"]) <= set(pool), "指定原题不在已学范围")
    return enqueue(
        c,
        kind,
        query={"ranked": ns, "pool": pool, "allowed": allowed, "rules": settings(c)},
        config=conf,
    )


def draft(c, j, d):
    cfg = j["config"]
    check(len(d["items"]) == cfg["count"], "题数不符")
    items = []
    allowed = set(j["query"]["allowed"])
    for i in d["items"]:
        mode = i["mode"]
        check(mode in cfg["modes"], "模式不符")
        if mode == MODES[0]:
            qid = i["id"]
            check(qid in j["query"]["pool"], "原题不在候选库")
        else:
            data = {**i["question"], "mode": mode}
            data.update(purpose=i["purpose"], rubric=i["rubric"])
            refs = data.get("related", [])
            check(mode == MODES[-1] or refs, "缺少来源")
            check(set(refs) <= set(j["query"]["pool"]), "改编来源超范围")
            check(mode != "多题融合" or len(set(refs)) >= 2, "多题融合至少两道原题")
            qid = insert(c, data, today())
        q = question(c, qid)
        check(set(topic_ids(q)) <= allowed, "含未确认或范围外知识与方法")
        if not cfg.get("allow_cross_chapter", True):
            check(len({node(c, x)["chapter"] for x in topic_ids(q)}) == 1, "禁止跨章")
        if mode == "跨章节综合":
            check(
                len({node(c, x)["chapter"] for x in topic_ids(q)}) >= 2,
                "缺少跨章节联系",
            )
        check(
            i["purpose"].strip()
            and i["rubric"].strip()
            and (q["solution"] or q["reference"] or i.get("solution")),
            "设计理由、评分或解答缺失",
        )
        check(
            isinstance(i["points"], int)
            and i["points"] > 0
            and i["age"] in ["新", "历史"],
            "分值或时间分类错误",
        )
        items.append(
            {k: i[k] for k in ("points", "mode", "purpose", "rubric", "age")}
            | {
                "id": qid,
                "solution": i.get("solution") or q["solution"] or q["reference"],
            }
        )
    check(
        len({i["id"] for i in items}) == len(items)
        and sum(i["points"] for i in items) == cfg["total"],
        "重复题目或总分不符",
    )
    covered = {
        n
        for i in items
        for n in [question(c, i["id"])["topic_id"], *question(c, i["id"])["secondary"]]
    }
    check(len(covered) >= cfg["coverage"], "覆盖不足")
    dist = {"新": 0, "历史": 0, "陌生": 0}
    for i in items:
        dist[i["age"] if i["mode"] == MODES[0] else "陌生"] += i["points"]
    expected = [100 - cfg["history"] - cfg["novel"], cfg["history"], cfg["novel"]]
    if any(
        abs(p * 100 / cfg["total"] - target) > 1
        for p, target in zip(dist.values(), expected)
    ):
        check(
            d.get("adjustment", "").strip(),
            "比例偏离计划，请说明题库规模或进度等调整依据",
        )
    v = enqueue(
        c,
        "verify_questions",
        query={"source": j["id"], "ids": [i["id"] for i in items]},
    )
    c.execute(
        "update dispatch set parent=?,origin=(select origin from dispatch where job_id=?) where job_id=?",
        (j["id"], j["id"], v),
    )
    return {
        "items": items,
        "distribution": dist,
        "adjustment": d.get("adjustment", ""),
        "verify": v,
    }


def verify(c, j, d):
    byid = {e["id"]: e for e in d["checks"]}
    check(
        set(byid) == set(j["query"]["ids"]) and len(byid) == len(d["checks"]),
        "验证清单不符",
    )
    passed = True
    for qid, e in byid.items():
        status = e["status"]
        check(status in VERIFIED + ["验证失败", "待人工确认", "待验证"], "验证状态无效")
        if status in VERIFIED:
            check(
                all(
                    isinstance(e.get(k), str) and e[k].strip()
                    for k in [
                        "conditions",
                        "independent",
                        "calculation",
                        "boundary",
                        "rubric",
                        "scope",
                    ]
                ),
                "缺少六步验证依据",
            )
            if status != VERIFIED[0]:
                file = e.get("evidence", "")
                check(
                    file.startswith(("Questions/", "Reports/"))
                    and path(file).is_file()
                    and path(file).stat().st_size,
                    "缺少验证文件",
                )
                e["sha256"] = hashlib.sha256(path(file).read_bytes()).hexdigest()
        else:
            passed = False
        c.execute("update questions set verification=? where id=?", (status, qid))
        audit(c, "验证", e)
    if passed and j["query"].get("source"):
        from .paper import publish

        src = job(c, j["query"]["source"])
        if src["type"] == "generate_exam":
            publish(c, src)
        else:
            for qid in byid:
                c.execute("update questions set due=? where id=?", (today(), qid))
    return passed
