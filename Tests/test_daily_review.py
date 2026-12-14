import json
import shutil
import sqlite3
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from Backend.app import app
from Backend.bank import add_node, insert
from Backend.reviews import defer, event, generate, self_assess, strict_submit
from Backend.store import BASE, one, rows, today, tx


def make_question(c, name, minutes=20, due=None):
    add_node(c, {"subject": "HM", "chapter": "复习测试", "name": name, "learned": today(), "importance": 0.8})
    qid = insert(
        c,
        {
            "subject": "HM", "chapter": "复习测试", "topic": name,
            "kind": "计算", "body": "计算 " + name + " 中的 $1+1$",
            "solution": "将 1 与 1 相加，得 2。", "difficulty": 2,
            "minutes": minutes,
        },
        due or today(),
    )
    c.execute("update questions set due=? where id=?", (due or today(), qid))
    return qid


def test_queue_generation_is_idempotent_and_respects_budget(home):
    with tx() as c:
        q1 = make_question(c, "题目一", 20)
        q2 = make_question(c, "题目二", 20)
        first = generate(c, budget_minutes=25)
        again = generate(c, budget_minutes=180)
        assert first["id"] == again["id"]
        assert len(rows(c, "select * from review_sessions")) == 1
        assert len(rows(c, "select * from review_items")) == 2
        assert first["scheduled_count"] == 1
        assert first["waitlisted_count"] == 1
        assert first["estimated_minutes"] == 20
        assert {x["qid"] for x in first["items"]} == {q1, q2}


def test_v3_database_migrates_to_v6_without_losing_rows(tmp_path, monkeypatch):
    root = tmp_path / "legacy"
    (root / "Database").mkdir(parents=True)
    monkeypatch.setenv("STUDY_HOME", str(root))
    db = root / "Database" / "study.sqlite3"
    with sqlite3.connect(db) as c:
        c.executescript((BASE / "Backend/schema.sql").read_text(encoding="utf8"))
        c.executescript((BASE / "Backend/v2.sql").read_text(encoding="utf8"))
        c.executescript((BASE / "Backend/v3.sql").read_text(encoding="utf8"))
        c.execute("insert into nodes(subject,chapter,name,kind,learned,importance,frequent) values('HM','旧章','旧节点','知识点','2026-12-14',0.5,0)")
        c.commit()
    from Backend.store import init

    init()
    with sqlite3.connect(db) as c:
        assert c.execute("pragma user_version").fetchone()[0] == 6
        assert c.execute("select name from nodes where name='旧节点'").fetchone()
        assert not c.execute("pragma foreign_key_check").fetchall()
        assert c.execute("pragma integrity_check").fetchone()[0] == "ok"


def test_restore_rejects_v6_backup_missing_required_table(home):
    from Backend.store import dbpath, restore

    backup_dir = home / "Backups"
    bad_name = "broken-v6.sqlite3"
    shutil.copy2(dbpath(), backup_dir / bad_name)
    with sqlite3.connect(backup_dir / bad_name) as c:
        c.execute("drop table answer_versions")
        c.commit()
    before = dbpath().read_bytes()
    with pytest.raises(ValueError, match="数据库结构不匹配"):
        restore(bad_name)
    assert dbpath().read_bytes() == before


def test_queue_excludes_future_due_and_active_exam_questions(home):
    with tx() as c:
        active = make_question(c, "闭卷中的题")
        due = make_question(c, "普通到期题")
        future = make_question(c, "未来题", due=(date.today() + timedelta(days=3)).isoformat())
        c.execute(
            "insert into jobs(id,type,inputs,query,config,created,status,result,error) values('J-test','generate_exam','[]','{}','{}',?,'等待执行','null','')",
            ("2026-12-14T00:00:00",),
        )
        c.execute(
            "insert into exams(id,config,items,status,folder,created) values('J-test','{}',?,'待作答','Exams/Special/J-test','2026-12-14')",
            (json.dumps([{"id": active}]),),
        )
        session = generate(c, budget_minutes=90)
        ids = {x["qid"] for x in session["items"]}
        assert ids == {due}
        assert future not in ids and active not in ids


def test_defer_is_not_completion_and_quick_self_assessment_does_not_change_mastery(home, monkeypatch):
    with tx() as c:
        qid = make_question(c, "延期题")
        session = generate(c)
        item_id = session["items"][0]["id"]
        defer(c, item_id)
        assert one(c, "select status from review_items where id=?", item_id)["status"] == "已延期"
        assert not rows(c, "select * from review_submissions")
        next_day = (date.today() + timedelta(days=1)).isoformat()
        monkeypatch.setattr("Backend.reviews.today", lambda: next_day)
        next_session = generate(c, next_day, 90)
        assert next_session["items"][0]["id"] == item_id
        self_assess(c, item_id, {"assessment": "熟练完成"})
        assert one(c, "select level from questions where id=?", qid)["level"] is None
        assert one(c, "select due from questions where id=?", qid)["due"] == (date.today() + timedelta(days=8)).isoformat()
        assert one(c, "select status from review_items where id=?", item_id)["status"] == "已完成"


def test_strict_answer_visibility_and_submission_state(home):
    with tx() as c:
        make_question(c, "严格题")
        session = generate(c)
        item_id = session["items"][0]["id"]
        event(c, item_id, "start", {"mode": "严格测试"})
        with pytest.raises(ValueError, match="不可查看答案"):
            event(c, item_id, "view_answer")
        submitted = strict_submit(c, item_id, {"answer_text": "完整过程"})
        assert submitted["status"] == "待批改"
        assert one(c, "select status from review_items where id=?", item_id)["status"] == "待批改"
        assert one(c, "select answer_text from review_submissions where item_id=?", item_id)["answer_text"] == "完整过程"
        with pytest.raises(ValueError):
            strict_submit(c, item_id, {"answer_text": "重复提交"})


def test_paused_timer_and_events_are_persistent(home):
    with tx() as c:
        make_question(c, "计时题")
        item_id = generate(c)["items"][0]["id"]
        event(c, item_id, "start", {"mode": "训练"})
        event(c, item_id, "request_hint")
        event(c, item_id, "pause")
        item = one(c, "select * from review_items where id=?", item_id)
        assert item["timer_started_at"] is None
        assert item["requested_hint"] == 1
        assert [x["event_type"] for x in rows(c, "select event_type from review_events where item_id=? order by id", item_id)] == ["start", "request_hint", "pause"]


def test_review_api_and_bound_answer_upload_preserve_original(home, tmp_path):
    with tx() as c:
        make_question(c, "API复习题")
    with TestClient(app) as client:
        client.headers.update({"x-study": "local"})
        session = client.post("/api/reviews/generate", json={"budget_minutes": 60}).json()
        assert session["scheduled_count"] == 1
        item = session["items"][0]
        assert client.get("/api/reviews/today").json()["id"] == session["id"]
        client.post("/api/reviews/items/" + item["id"] + "/event", json={"action": "start", "mode": "严格测试"}).raise_for_status()
        submitted = client.post("/api/reviews/items/" + item["id"] + "/submit", json={"answer_text": "手写内容稍后上传"})
        assert submitted.json()["status"] == "待批改"

        pdf_path = tmp_path / "answer.pdf"
        canvas = Canvas(str(pdf_path), pagesize=A4, invariant=1)
        canvas.drawString(40, 800, "synthetic review answer")
        canvas.save()
        response = client.post(
            "/api/upload",
            data={"review_item": item["id"]},
            files={"file": ("answer.pdf", pdf_path.read_bytes(), "application/pdf")},
        )
        assert response.status_code == 200, response.text
        digest = response.json()["file"]
        with tx(False) as c:
            submission = one(c, "select * from review_submissions where item_id=?", item["id"])
            stored = one(c, "select path from files where id=?", digest)
            assert submission["file_id"] == digest
            assert submission["status"] == "待批改"
            assert (home / stored["path"]).read_bytes() == pdf_path.read_bytes()


def test_incremental_upload_reuses_source_but_keeps_business_associations(home, tmp_path):
    with tx() as c:
        qid = make_question(c, "增量归档题")
    pdf_path = tmp_path / "margin-note.pdf"
    canvas = Canvas(str(pdf_path), pagesize=A4, invariant=1)
    canvas.drawString(40, 800, "synthetic handwritten-work source")
    canvas.save()
    payload = pdf_path.read_bytes()
    with TestClient(app) as client:
        client.headers.update({"x-study": "local"})
        first = client.post(
            "/api/study-uploads",
            data={
                "upload_mode": "single", "submission_type": "attempt", "processing_mode": "archive",
                "idempotency_key": "attempt-upload-1", "question_id": qid,
                "attempt_status": "unknown", "independence": "unknown",
            },
            files={"files": ("margin-note.pdf", payload, "application/pdf")},
        )
        assert first.status_code == 200, first.text
        first_json = first.json()
        attempt_id = first_json["items"][0]["upload_item"]["attempt_id"]
        assert first_json["processing_status"] == "archived_only"
        assert first_json["ai_invoked"] is False

        replay_data = {
            "upload_mode": "single", "submission_type": "attempt", "processing_mode": "archive",
            "idempotency_key": "attempt-upload-1", "question_id": qid,
            "attempt_status": "unknown", "independence": "unknown",
        }
        replay = client.post(
            "/api/study-uploads",
            data=replay_data,
            files={"files": ("margin-note.pdf", payload, "application/pdf")},
        )
        assert replay.json()["idempotent_replay"] is True

        mismatch = client.post(
            "/api/study-uploads",
            data={**replay_data, "processing_mode": "queue"},
            files={"files": ("margin-note.pdf", payload, "application/pdf")},
        )
        assert mismatch.status_code == 400

        correction = client.post(
            "/api/study-uploads",
            data={
                "upload_mode": "batch", "submission_type": "correction", "processing_mode": "confirm",
                "idempotency_key": "correction-upload-1", "question_id": qid, "attempt_id": attempt_id,
            },
            files={"files": ("margin-note.pdf", payload, "application/pdf")},
        )
        assert correction.status_code == 200, correction.text
        assert correction.json()["items"][0]["file_reused"] is True
        assert correction.json()["items"][0]["upload_item"]["attempt_id"] == attempt_id
        assert correction.json()["items"][0]["upload_item"]["correction_id"]

        contradictory = client.post(
            "/api/study-uploads",
            data={
                "upload_mode": "single", "submission_type": "attempt", "processing_mode": "archive",
                "idempotency_key": "bad-independent", "question_id": qid,
                "activity_type": "independent_retest", "independence": "hinted", "hint_used": "1",
            },
            files={"files": ("other.pdf", payload + b" ", "application/pdf")},
        )
        assert contradictory.status_code == 400

    with tx(False) as c:
        assert len(rows(c, "select * from files")) == 1
        assert len(rows(c, "select * from upload_sessions")) == 2
        assert len(rows(c, "select * from upload_items")) == 2
        assert len(rows(c, "select * from study_attempts")) == 1
        assert len(rows(c, "select * from attempt_revisions")) == 1
        assert len(rows(c, "select * from correction_records")) == 1
        assert len(rows(c, "select * from attempts")) == 0
        assert len(rows(c, "select * from changes")) == 0


def test_region_color_and_semantic_confidence_are_separate_and_pending(home, tmp_path):
    from Backend.incremental import add_region
    from Backend.store import archive

    pdf_path = tmp_path / "region.pdf"
    canvas = Canvas(str(pdf_path), pagesize=A4, invariant=1)
    canvas.drawString(40, 800, "color is only a visual cue")
    canvas.save()
    with tx() as c:
        archived = archive(c, "region.pdf", pdf_path.read_bytes(), auto=False)
        region = add_region(c, {
            "source_id": archived["file"], "page": 1, "normalized_box": [0.1, 0.1, 0.5, 0.3],
            "region_type": "unknown", "detected_color": "red", "color_confidence": 0.93,
            "semantic_confidence": 0.41, "recognized_text": "candidate text",
        })
        assert region["color_confidence"] == 0.93
        assert region["semantic_confidence"] == 0.41
        assert region["review_status"] == "needs_review"
