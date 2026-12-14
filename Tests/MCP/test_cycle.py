"""HTTP transport + captured structured responses, synthetic mark, no network."""

from pathlib import Path
import json, base64, hashlib
from Backend.store import tx, path, rows, job, today
from Tests.MCP.test_bridge import Replay, client as client
from Tests.sample import sample
from Workers.runner import once

FIX = Path(__file__).parent / "evidence"


def saved(pattern, old="", new=""):
    s = next((FIX / "Workspaces").glob(pattern)).read_text(encoding="utf8")
    return json.loads(s.replace(old, new) if old else s)


def test_cycle(client, monkeypatch):
    c = client
    pdf = (FIX / "input.pdf").read_bytes()
    monkeypatch.setattr("StudyMCP.files.download", lambda url, hosts: pdf)
    f = dict(download_url="https://files.oaiusercontent.com/test", file_id="file_t")
    upload = c.ok(
        "upload_study_files",
        files=[f],
        subject="HM",
        study_date="2026-12-10",
        document_type="练习",
    )
    assert upload["status"] == "received"
    assert once(Replay(saved("J-816*/**/main.json"))) == upload["job_id"]
    q = c.ok("search_questions", keyword="最小值")["items"][0]
    assert (
        "solution" not in c.ok("get_question_detail", question_id=q["id"])["question"]
    )
    c.ok("get_related_questions", question_id=q["id"])
    c.ok("get_knowledge_relations", knowledge_point_id=q["topic_id"])
    args = dict(
        subject="HM",
        exam_date="2026-12-13",
        exam_type="专项",
        question_count=1,
        total_score=10,
        duration_minutes=10,
        variant_modes=["参数变式"],
        difficulty="2",
        novel_question_ratio=100,
        historical_knowledge_ratio=0,
    )
    e = c.ok("generate_exam", **args)["job_id"]
    assert c.ok("generate_exam", **args)["job_id"] == e
    assert once(Replay(saved("J-8d*/538*/main.json", "HM-50FA42D2B741", q["id"]))) == e
    verify = c.ok("get_task_result", job_id=e)["result"]["verify"]
    assert c.call("get_exam_paper", exam_id=e)["isError"]
    with tx(False) as db:
        qid = job(db, verify)["query"]["ids"][0]
    assert (
        once(
            Replay(
                *[
                    saved("J-523*/**/" + part + ".json", "HM-BA4BCED36A83", qid)
                    for part in ("main", "compare")
                ]
            )
        )
        == verify
    )
    assert c.ok("get_task_status", job_id=verify)["status"] == "completed"
    assert c.call("get_question_detail", question_id=q["id"])["isError"]
    assert c.call("get_exam_results", exam_id=e)["isError"]
    assert c.call("get_artifact", artifact_id="grade-" + e)["isError"]
    assert c.ok("get_exam_detail", exam_id=e)["exam"]["total"] == 10
    assert c.ok("open_study_uploader", exam_id=e)["mode"] == "exam"
    r = c.call("get_exam_paper", exam_id=e)
    data = base64.b64decode(r["content"][1]["resource"]["blob"])
    assert (
        data.startswith(b"%PDF")
        and hashlib.sha256(data).hexdigest() == r["structuredContent"]["sha256"]
    )
    a = r["structuredContent"]
    part = c.call(
        "read_artifact_chunk", artifact_id=a["artifact_id"], sha256=a["sha256"], index=0
    )
    assert base64.b64decode(part["_meta"]["studyChunk"]) == data
    assert c.call(
        "read_artifact_chunk", artifact_id="grade-" + e, sha256="0" * 64, index=0
    )["isError"]
    assert c.http.get("/artifacts/paper-" + e).content == data
    sample(
        path("Inbox/answer.pdf"),
        "模拟答卷",
        ["independent, timed 300s, no hint, no reference", "y=(x-2)^2+1"],
    )
    pdf = path("Inbox/answer.pdf").read_bytes()
    a = c.ok("upload_exam_answer", files=[f], exam_id=e, auto_grade=False)
    assert not a["job_id"] and a["source_ids"]
    assert c.call("open_study_uploader", exam_id=e)["isError"]
    g = c.ok("grade_exam", exam_id=e, source_id=a["source_ids"][0])["job_id"]
    m = dict(
        id=qid,
        score=2,
        seconds=300,
        independent=True,
        timed=True,
        hint=False,
        viewed=False,
        errors=["分类讨论不完整"],
        steps="配方",
        feedback="仅配方2分",
        training="分类",
        card="顶点位置",
    )
    assert once(Replay(dict(marks=[m]))) == g
    assert c.ok("get_exam_results", exam_id=e)["report"]["score"] == 2
    assert c.ok("get_exam_analysis", exam_id=e)["report"]["changes"]
    assert (
        c.ok("get_artifact", artifact_id="grade-" + e)["mime_type"]
        == "application/json"
    )
    assert c.ok("grade_exam", exam_id=e, source_id=a["source_ids"][0])["job_id"] == g
    assert c.call("retry_task", job_id=g)["isError"]
    with tx(False) as db:
        assert len(rows(db, "select * from attempts")) == 1
    for tool, kw in (
        ("verify_questions", dict(question_ids=[q["id"]])),
        (
            "generate_variants",
            dict(question_ids=[q["id"]], variant_modes=["条件变式"], question_count=1),
        ),
    ):
        jid = c.ok(tool, **kw)["job_id"]
        c.ok("cancel_task", job_id=jid)
    rid = c.ok("generate_study_report", period="daily", end_date=today())["job_id"]
    once(Replay({"text": "样例报告"}))
    assert c.ok("get_artifact", artifact_id="report-" + rid)["size"] > 0
