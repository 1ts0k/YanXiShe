import json
from datetime import date, timedelta
from Backend.store import one, rows, settings, today, check, now, SUB
from Backend.bank import expand, topic_ids


def locked(c):
    return bool(c.execute("select 1 from exams where status!='已批改'").fetchone())


def page(items, a):
    off = a.get("offset", 0)
    return list(items)[off : off + a.get("limit", 30)]


def sources(c, a):
    items = rows(
        c,
        """select f.id source_id,f.name,f.pages,f.created,r.received,r.document_type,r.exam_id,
    coalesce(r.study_date,(select day from logs where file=f.id limit 1)) study_date,
    coalesce(r.subject,(select subject from logs where file=f.id limit 1)) subject,
    (select status from jobs where json_extract(query,'$.file')=f.id order by rowid desc limit 1) status,
    (select count(distinct qid) from origins where file=f.id) question_count,
    (select count(*) from jobs where status='等待审核' and json_extract(query,'$.file')=f.id) review_count,
    (select count(*) from origins o where o.file=f.id and o.rowid=(select min(rowid) from origins where qid=o.qid)) new_questions
    from files f left join receipts r on r.source_id=f.id order by f.rowid desc""",
    )
    if "source_id" in a:
        fid = a["source_id"]
        item = next((x for x in items if x["source_id"] == fid), None)
        check(item is not None, "未找到对应记录")
        item["question_ids"] = [
            x["qid"]
            for x in rows(c, "select distinct qid from origins where file=?", fid)
        ]
        item["nodes"] = rows(
            c,
            "select id,name from nodes where id in (select node from notes where file=? union select topic from questions join origins on qid=questions.id where file=?)",
            fid,
            fid,
        )
        return {"source": item}
    return {
        "items": page(
            (x for x in items if not a.get("subject") or a["subject"] == x["subject"]),
            a,
        )
    }


def questions(c, name, a):
    if name == "get_knowledge_relations":
        i = a["knowledge_point_id"]
        return {"items": page(rows(c, "select * from edges where a=? or b=?", i, i), a)}
    check(not locked(c), "闭卷")
    qs = [expand(r) for r in rows(c, "select * from questions where due is not null")]

    def public(q):
        return {
            k: q[k]
            for k in "id subject chapter topic topic_id secondary prerequisites kind body difficulty first last level source due verification".split()
        }

    if "question_id" in a:
        i = a["question_id"]
        q = next((q for q in qs if q["id"] == i), None)
        check(q is not None, "未找到对应记录")
        related = [
            p
            for p in qs
            if p["id"] != i
            and (
                p["id"] in q["related"]
                or i in p["related"]
                or set(topic_ids(p)) & set(topic_ids(q))
            )
        ]
        if name == "get_related_questions":
            return {"items": page(map(public, related), a)}
        return {
            "question": dict(
                public(q),
                latex=q["latex"],
                related=[r["id"] for r in related],
                origins=rows(
                    c, "select file as source_id,page,box from origins where qid=?", i
                ),
                attempts=rows(
                    c,
                    "select day,score,total,json_extract(detail,'$.seconds') seconds from attempts where qid=?",
                    i,
                ),
            )
        }
    aliases = dict(
        mastery_level="level",
        first_study_date="first",
        last_review_date="last",
        source_type="source",
    )

    def match(q):
        for k, v in a.items():
            if (
                k in ("subject", "chapter", "difficulty", *aliases)
                and q[aliases.get(k, k)] != v
            ):
                return False
            if (
                k == "keyword"
                and v.casefold() not in (q["body"] + q["topic"]).casefold()
            ):
                return False
            if k == "knowledge_point_id" and v not in topic_ids(q):
                return False
            if (
                k == "error_type"
                and v not in q["errors"]
                and not c.execute(
                    "select 1 from attempts,json_each(detail,'$.errors') where qid=? and value=?",
                    (q["id"], v),
                ).fetchone()
            ):
                return False
        return True

    qs.sort(
        key=lambda x: x[a.get("sort", "due")] or "", reverse=a.get("descending", False)
    )
    return {"items": page((public(x) for x in qs if match(x)), a)}


def progress(c, name, a):
    if name == "get_due_reviews":
        check(not locked(c), "闭卷")
        items = rows(
            c,
            """select q.id,q.subject,n.name,q.topic,q.level,q.due,q.stage,q.last,
            coalesce((select json_extract(detail,'$.action') from attempts where qid=q.id order by id desc limit 1),'首次评估') reason
            from questions q join nodes n on n.id=q.topic where due<=? order by due""",
            today(),
        )
    else:
        items = rows(
            c,
            "select id,name,subject,chapter,learned,level,last from nodes where learned is not null order by level,learned",
        )
        if name == "get_weak_points":
            items = [n for n in items if n["level"] is not None and n["level"] <= 2]
    items = page(
        (n for n in items if "subject" not in a or n["subject"] == a["subject"]), a
    )
    for n in items:
        n["assessment"] = "待评估" if n["level"] is None else "已评估"
        if name in ("get_mastery_report", "get_weak_points"):
            n["history"] = rows(
                c,
                """select a.day,a.score,a.total,h.before,h.after,h.reason from changes h
                 join attempts a on a.id=h.attempt where h.target=? order by a.id""",
                "K" + str(n["id"]),
            )
            n["errors"] = sum(x["score"] < x["total"] for x in n["history"])
            n["score_rate"] = (
                sum(x["score"] for x in n["history"])
                / sum(x["total"] for x in n["history"])
                if n["history"]
                else None
            )
    return {"items": items}


def daily(c, a):
    day = a["study_date"]
    check(day <= today() and len(a) > 1, "日期无效")
    records = a.get("subject_records", [])
    check(len(records) == len({x["subject"] for x in records}), "重复科目")
    check(
        sum(x.get("minutes", 0) for x in records)
        <= a.get("effective_study_minutes", 1440),
        "时长冲突",
    )
    payload = json.dumps(a, sort_keys=True, ensure_ascii=False)
    old = rows(
        c, "select version from daily_reports where day=? and payload=?", day, payload
    )
    version = (
        old[0]["version"]
        if old
        else one(c, "select count(*)+1 v from daily_reports where day=?", day)["v"]
    )
    if not old:
        c.execute(
            "insert into daily_reports(day,version,payload,created) values(?,?,?,?)",
            (day, version, payload, now()),
        )
    return dict(study_date=day, version=version, duplicate=bool(old))


def study(c, name, a):
    if name == "get_study_plan":
        cfg = settings(c)
        plan = {
            k: cfg[k]
            for k in (
                "start",
                "target",
                "tentative",
                "school",
                "outline",
                "paper",
                "politics",
            )
        }
        plan["latest"] = rows(
            c,
            "select day,json_extract(payload,'$.tomorrow_plan') plan from daily_reports order by day desc,version desc limit 1",
        )
        return {"plan": plan}
    start = date.fromisoformat(a.get("date") or a["start_date"])
    end = date.fromisoformat(a.get("date") or a["end_date"])
    check(0 <= (end - start).days < 366, "范围无效")
    trend = []
    total = {}
    streak = 0
    for i in range((end - start).days + 1):
        day = (start + timedelta(days=i)).isoformat()
        logs = rows(c, "select subject,minutes,topics,file from logs where day=?", day)
        versions = rows(
            c,
            "select version,payload from daily_reports where day=? order by version desc",
            day,
        )
        r = json.loads(versions[0]["payload"]) if versions else {}
        records = {x["subject"]: x for x in r.get("subject_records", [])}
        detail = {}
        for s in [a["subject"]] if a.get("subject") else SUB:
            ls = [x for x in logs if x["subject"] == s]
            minutes = records.get(s, {}).get(
                "minutes", sum(x["minutes"] for x in ls) or None
            )
            acts = one(
                c,
                "select count(*) attempts,sum(score<total) wrong from attempts join questions on qid=questions.id where day=? and subject=?",
                day,
                s,
            )
            ns = rows(
                c,
                "select id,chapter,name from nodes where learned=? and subject=?",
                day,
                s,
            )
            files = one(
                c,
                "select count(*) n from receipts where study_date=? and subject=?",
                day,
                s,
            )["n"]
            if ls or ns or acts["attempts"] or files or s in records:
                detail[s] = dict(
                    records.get(s, {}),
                    minutes=minutes,
                    learned=ns,
                    attempts=acts["attempts"],
                    wrong=acts["wrong"] or 0,
                    files=len(
                        {x["file"] for x in ls if x["file"]}
                        | {
                            x["source_id"]
                            for x in rows(
                                c,
                                "select source_id from receipts where study_date=? and subject=?",
                                day,
                                s,
                            )
                        }
                    ),
                )
                if minutes is not None:
                    total[s] = total.get(s, 0) + minutes
        minutes = (
            sum(x["minutes"] or 0 for x in detail.values())
            if any(x["minutes"] is not None for x in detail.values())
            else None
        )
        if not a.get("subject"):
            minutes = r.get("effective_study_minutes", minutes)
        streak = streak + 1 if minutes and minutes > 0 else 0
        if name == "get_daily_report":
            return {
                "report": dict(
                    date=day,
                    minutes=minutes,
                    subjects=detail,
                    submitted=r or None,
                    versions=len(versions),
                )
            }
        trend.append(
            dict(
                day=day,
                minutes=minutes,
                recorded=bool(detail or (r and not a.get("subject"))),
                **{
                    k: r.get(k)
                    for k in (
                        "plan_completion",
                        "live_study_status",
                        "non_study_phone_minutes",
                        "procrastination",
                        "unfinished_tasks",
                        "archive_status",
                    )
                    if not a.get("subject")
                },
            )
        )

    def mean(xs):
        return sum(xs) / len(xs) if xs else None

    return {
        "summary": dict(
            trend=trend,
            minutes=sum(x["minutes"] or 0 for x in trend)
            if any(x["minutes"] is not None for x in trend)
            else None,
            subject_minutes=total,
            study_days=sum(bool(x["minutes"]) for x in trend),
            streak_at_end=streak,
            missing=[x["day"] for x in trend if not x["recorded"]],
            plan_completion=mean(
                [
                    x["plan_completion"]
                    for x in trend
                    if x.get("plan_completion") is not None
                ]
            ),
            live_rate=mean(
                [
                    x["live_study_status"] == "已直播"
                    for x in trend
                    if x.get("live_study_status") in ("已直播", "未直播")
                ]
            ),
        )
    }


def exams(c, name, a):
    def view(r):
        cfg = json.loads(r["config"])
        return {k: r[k] for k in ("id", "created", "status", "score")} | {
            k: cfg.get(k)
            for k in ("subject", "scheduled", "minutes", "total", "category", "count")
        }

    if name == "list_exams":
        return {
            "items": page(
                map(view, rows(c, "select * from exams order by rowid desc")), a
            )
        }
    eid = a["exam_id"]
    e = one(c, "select * from exams where id=?", eid)
    if name == "get_exam_detail":
        return {"exam": view(e)}
    check(e["status"] == "已批改" and not locked(c), "未解锁")
    report = json.loads(e["report"])
    report.update(
        score=e["score"],
        changes=rows(
            c,
            "select target,before,after,reason from changes join attempts on attempts.id=changes.attempt where exam=?",
            eid,
        ),
    )
    if name == "get_exam_analysis":
        report["history"] = [
            view(r)
            for r in rows(
                c,
                "select * from exams where score is not null and created<? and json_extract(config,'$.subject')=?",
                e["created"],
                view(e)["subject"],
            )
        ]
    return {"report": report}
