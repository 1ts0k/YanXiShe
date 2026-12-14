"""Local, append-only MarginNote upload and study-evidence records.

Recognition and matching remain explicitly pending until evidence is reviewed.
This module never invokes an AI executor.
"""

import hashlib
import json
import uuid
from datetime import date

from Backend.store import audit, check, dump, now, one, rows, today


def _id(prefix):
    return prefix + "-" + uuid.uuid4().hex[:16]


def request_fingerprint(options, files):
    relevant = {k: v for k, v in options.items() if k != "request_fingerprint"}
    body = json.dumps({"options": relevant, "files": files}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def start_session(c, data):
    key = str(data.get("idempotency_key", "")).strip()
    check(1 <= len(key) <= 160, "请提供有效的幂等键")
    existing = c.execute("select * from upload_sessions where idempotency_key=?", (key,)).fetchone()
    if existing:
        check(existing["request_fingerprint"] == data["request_fingerprint"], "幂等键已用于不同的上传请求")
        return dict(existing), True
    mode = data.get("upload_mode", "single")
    processing = data.get("processing_mode", "confirm")
    subtype = data.get("submission_type", "study_material")
    check(mode in ("single", "batch"), "上传模式无效")
    check(processing in ("immediate", "queue", "archive", "confirm"), "处理模式无效")
    check(subtype in ("study_material", "question", "attempt", "correction", "answer"), "上传用途无效")
    day = data.get("study_date")
    if day:
        date.fromisoformat(day)
        check(day <= today(), "学习日期不能晚于今天")
    sid = _id("US")
    c.execute(
        "insert into upload_sessions(id,upload_mode,source_type,study_date,processing_mode,status,idempotency_key,created_at,request_fingerprint) values(?,?,?,?,?,?,?,?,?)",
        (sid, mode, data.get("source_type", "local"), day, processing, "received", key, now(), data["request_fingerprint"]),
    )
    return one(c, "select * from upload_sessions where id=?", sid), False


def register_upload(c, session, file_result, data):
    """Attach a source to this business upload, even when its bytes already exist."""
    source_id = file_result.get("file")
    check(source_id and c.execute("select 1 from files where id=?", (source_id,)).fetchone(), "原件尚未归档")
    subtype = data.get("submission_type", "study_material")
    question_id = data.get("question_id") or None
    check(subtype not in ("attempt", "correction", "answer") or question_id, "此上传用途需要选择题目")
    if question_id:
        one(c, "select id from questions where id=?", question_id)
    attempt_id = data.get("attempt_id") or None
    correction_id = None
    if attempt_id:
        attempt = one(c, "select * from study_attempts where id=?", attempt_id)
        check(attempt["question_id"] == question_id, "作答记录与题目不匹配")
    if subtype == "correction":
        check(attempt_id, "订正必须关联原始作答")
    idem = str(data.get("item_idempotency_key") or (session["id"] + "|" + source_id + "|" + subtype))
    prior = c.execute("select * from upload_items where session_id=? and source_id=? and association_type=?", (session["id"], source_id, subtype)).fetchone()
    if prior:
        check(prior["question_id"] == question_id, "同一上传关联不能改绑到其他题目")
        check(not attempt_id or prior["attempt_id"] == attempt_id, "同一上传关联不能改绑到其他作答")
    if subtype == "attempt":
        activity = data.get("activity_type", "original")
        check(activity in ("original", "independent_retest"), "作答类型无效")
        if activity == "independent_retest":
            check(data.get("independence", "unknown") == "independent", "独立复测必须明确标记为独立")
            check(data.get("hint_used") in (0, "0", False) and data.get("answer_viewed") in (0, "0", False), "独立复测不能使用提示或查看答案")
        if data.get("independence") == "independent":
            check(data.get("hint_used") in (0, "0", False) and data.get("answer_viewed") in (0, "0", False), "使用提示或查看答案时不能标记为独立")
        if attempt_id:
            check(attempt["activity_type"] == activity, "作答类型与原记录不匹配")
        reused = c.execute(
            """select r.id,r.attempt_id,a.activity_type from attempt_revisions r
            join study_attempts a on a.id=r.attempt_id
            where r.source_id=? and a.question_id=? order by r.rowid limit 1""",
            (source_id, question_id),
        ).fetchone()
        if reused:
            check(not attempt_id or attempt_id == reused["attempt_id"], "同题同源修订已关联其他作答")
            check(reused["activity_type"] == activity, "同一原件已关联不同类型的作答，不能静默复用")
            attempt_id = reused["attempt_id"]
    if prior:
        return dict(prior), True
    item_id = _id("UI")
    c.execute(
        "insert into upload_items(id,session_id,source_id,question_id,attempt_id,association_type,matching_status,duplicate_source,review_status,created_at) values(?,?,?,?,?,?,?,?,?,?)",
        (item_id, session["id"], source_id, question_id, attempt_id, subtype, "confirmed" if question_id else "unmatched", int(bool(file_result.get("duplicate"))), "needs_review" if not question_id else "pending", session["created_at"]),
    )
    if subtype == "attempt":
        attempt_id = attempt_id or _id("ATT")
        if reused:
            c.execute("update upload_sessions set status='received' where id=?", (session["id"],))
            audit(c, "复用已归档作答修订", {"session": session["id"], "item": item_id, "revision": reused["id"]})
            return one(c, "select * from upload_items where id=?", item_id), False
        if not c.execute("select 1 from study_attempts where id=?", (attempt_id,)).fetchone():
            status = data.get("attempt_status", "unknown")
            check(status in ("not_attempted", "unknown", "partial", "completed", "needs_review"), "作答状态无效")
            independence = data.get("independence", "unknown")
            check(independence in ("independent", "hinted", "answer_viewed", "unknown"), "独立性状态无效")
            occurred_at = data.get("occurred_at")
            if occurred_at:
                from datetime import datetime
                datetime.fromisoformat(occurred_at)
            for flag in (data.get("hint_used"), data.get("answer_viewed")):
                check(flag is None or int(flag) in (0, 1), "提示和答案查看状态必须为是、否或未知")
            c.execute(
                "insert into study_attempts(id,question_id,activity_type,status,occurred_at,independence,hint_used,answer_viewed,elapsed_seconds,created_at) values(?,?,?,?,?,?,?,?,?,?)",
                (attempt_id, question_id, activity, status, occurred_at, independence, data.get("hint_used"), data.get("answer_viewed"), data.get("elapsed_seconds"), session["created_at"]),
            )
        revision = c.execute("select coalesce(max(revision_no),0)+1 from attempt_revisions where attempt_id=?", (attempt_id,)).fetchone()[0]
        c.execute(
            "insert into attempt_revisions(id,attempt_id,revision_no,source_id,content,latex,regions_json,recognition_status,idempotency_key,created_at) values(?,?,?,?,?,?,?,?,?,?)",
            (_id("AR"), attempt_id, revision, source_id, str(data.get("recognized_content") or ""), str(data.get("recognized_latex") or ""), dump(data.get("regions", [])), "needs_review", "attempt:" + attempt_id + ":" + source_id, session["created_at"]),
        )
        c.execute("update upload_items set attempt_id=? where id=?", (attempt_id, item_id))
    elif subtype == "correction" and question_id:
        check(attempt_id, "订正必须关联原始作答")
        existing_correction = c.execute(
            "select id from correction_records where attempt_id=? and source_id=?",
            (attempt_id, source_id),
        ).fetchone()
        if existing_correction:
            c.execute("update upload_items set correction_id=?,attempt_id=? where id=?", (existing_correction["id"], attempt_id, item_id))
            c.execute("update upload_sessions set status='received' where id=?", (session["id"],))
            audit(c, "复用已归档订正", {"session": session["id"], "item": item_id, "correction": existing_correction["id"]})
            return one(c, "select * from upload_items where id=?", item_id), False
        revision = c.execute("select coalesce(max(revision_no),0)+1 from correction_records where attempt_id=?", (attempt_id,)).fetchone()[0]
        correction_id = _id("COR")
        c.execute(
            "insert into correction_records(id,question_id,attempt_id,revision_no,source_id,content,latex,user_reason,regions_json,idempotency_key,created_at) values(?,?,?,?,?,?,?,?,?,?,?)",
            (correction_id, question_id, attempt_id, revision, source_id, str(data.get("recognized_content") or ""), str(data.get("recognized_latex") or ""), data.get("user_reason"), dump(data.get("regions", [])), idem, session["created_at"]),
        )
        c.execute("update upload_items set correction_id=?,attempt_id=? where id=?", (correction_id, attempt_id, item_id))
    elif subtype == "answer" and question_id:
        kind = data.get("answer_type", "source_reference")
        check(kind in ("source_reference", "ai_candidate"), "答案来源类型无效")
        version = c.execute("select coalesce(max(version_no),0)+1 from answer_versions where question_id=? and answer_type=?", (question_id, kind)).fetchone()[0]
        c.execute(
            "insert into answer_versions(id,question_id,answer_type,content,final_result,latex,source_id,source_page,source_regions,verification_status,version_no,created_at) values(?,?,?,?,?,?,?,?,?,?,?,?)",
            (_id("ANS"), question_id, kind, str(data.get("recognized_content") or ""), data.get("final_result"), data.get("recognized_latex"), source_id, data.get("source_page"), dump(data.get("regions", [])), "unverified", version, session["created_at"]),
        )
    c.execute("update upload_sessions set status=? where id=?", ("awaiting_review" if not question_id else "received", session["id"]))
    audit(c, "增量学习上传", {"session": session["id"], "item": item_id, "source": source_id, "type": subtype})
    return one(c, "select * from upload_items where id=?", item_id), False


def add_region(c, data):
    source = one(c, "select pages from files where id=?", data["source_id"])
    page = int(data["page"])
    check(1 <= page <= source["pages"], "区域页码超出原件")
    box = data["normalized_box"]
    check(isinstance(box, list) and len(box) == 4 and all(0 <= float(x) <= 1 for x in box) and box[0] < box[2] and box[1] < box[3], "区域坐标无效")
    color_confidence = data.get("color_confidence")
    semantic_confidence = data.get("semantic_confidence")
    for value in (color_confidence, semantic_confidence):
        check(value is None or 0 <= float(value) <= 1, "置信度须在 0 至 1 之间")
    region_id = _id("REG")
    c.execute(
        "insert into document_regions(id,source_id,question_id,attempt_id,correction_id,page,normalized_box,region_type,detected_color,color_confidence,semantic_confidence,recognized_text,recognized_latex,review_status,created_at) values(?,?,?,?,?,?,?,?,?,?,?,?,?,'needs_review',?)",
        (region_id, data["source_id"], data.get("question_id"), data.get("attempt_id"), data.get("correction_id"), page, dump(box), data.get("region_type", "unknown"), data.get("detected_color", "unknown"), color_confidence, semantic_confidence, data.get("recognized_text"), data.get("recognized_latex"), now()),
    )
    audit(c, "添加待审识别区域", region_id)
    return one(c, "select * from document_regions where id=?", region_id)


def list_uploads(c, limit=50):
    limit = max(1, min(200, int(limit)))
    return rows(c, "select s.id as session_id,s.upload_mode,s.study_date,s.processing_mode,s.status,s.created_at,i.id as item_id,i.source_id,i.question_id,i.attempt_id,i.correction_id,i.association_type,i.matching_status,i.matching_confidence,i.review_status from upload_sessions s left join upload_items i on i.session_id=s.id order by s.created_at desc limit ?", limit)
