import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import pytest
from starlette.testclient import TestClient
from Backend.bank import add_node
from Backend.store import tx, job, rows, today, path
from Tests.MCP.test_bridge import client as client, Replay
from StudyMCP.files import inspect
from Scripts.local_upload import create_app
from Workers.schedule import schedule
from Workers.runner import once


def test_schedule(client):
    c = client
    with tx() as db:
        for s in ("HM", "SS"):
            add_node(db, dict(subject=s, chapter="测试", name="概念", learned=today()))

    def run(d, h=14):
        return schedule(datetime(2026, 12, d, h, 0, tzinfo=timezone.utc))

    assert run(19, 13) == []
    assert run(20) == []
    weekly = run(19)
    monthly = run(26)
    assert len(set(weekly + monthly)) == 4
    assert run(26) == monthly
    with tx(False) as db:
        assert [job(db, j)["config"]["category"] for j in weekly + monthly] == [
            "周测",
            "周测",
            "月测",
            "月测",
        ]
    assert c.call(
        "generate_exam", exam_type="周测", subject="数学", exam_date="2026-12-27"
    )["isError"]


def test_local(home):
    with TestClient(
        create_app("local-test-only-abcdef"), base_url="http://127.0.0.1:8768"
    ) as c:
        assert c.get("/").status_code == 401
        auth = ("study", "local-test-only-abcdef")
        assert c.get("/", auth=auth).status_code == 200
        r = c.post(
            "/",
            auth=auth,
            headers={"origin": "http://127.0.0.1:8768"},
            files={"file": ("hello.md", b"# hello", "text/markdown")},
        )
        assert r.is_success, r.text
        assert once(Replay()) is None
        with tx(False) as db:
            assert job(db, r.json()["job"])["status"] == "等待执行"
            assert not rows(db, "select * from receipts")


def test_invalid_payload(client, monkeypatch):
    c = client
    assert c.call("import_study_pdf", source_id="a" * 64, path="C:/Users")["isError"]
    assert c.call(
        "generate_variants",
        question_ids=["; echo shell"],
        question_count=1,
        variant_modes=["参数变式"],
    )["isError"]

    def invalid(*args):
        raise OSError()

    monkeypatch.setattr("StudyMCP.files.download", invalid)
    assert (
        c.ok(
            "upload_study_files",
            files=[
                dict(file_id="test", download_url="https://files.oaiusercontent.com/a")
            ],
        )["status"]
        == "rejected"
    )
    assert c.ok("list_study_sources")["items"] == []
    with pytest.raises(ValueError):
        inspect(b"%PDF-broken", "sample.pdf", "application/pdf")
    with pytest.raises(ValueError):
        inspect(b"abc", "test.md", "image/png")
    jid = c.ok("generate_study_report", period="monthly", end_date=today())["job_id"]
    for i, exc in enumerate(
        [
            json.JSONDecodeError("x", "bad", 0),
            RuntimeError("NETWORK"),
            RuntimeError("QUOTA"),
            RuntimeError("LOGIN_REQUIRED"),
        ]
    ):
        if i:
            c.ok("retry_task", job_id=jid)
        once(Replay(exc))
        assert (
            c.ok("get_task_status", job_id=jid)["error_code"]
            == ["INVALID_JSON", "NETWORK", "QUOTA", "LOGIN_REQUIRED"][i]
        )
    assert c.call("retry_task", job_id=jid)["isError"]


def test_no_privilege_escalation(client):
    c = client
    c.auth(scope="study:read")
    for name in [
        "upload_study_files",
        "generate_exam",
        "grade_exam",
        "cancel_task",
        "get_artifact",
        "get_task_result",
        "submit_daily_report",
    ]:
        result = c.call(name)
        assert (
            result["isError"] and "insufficient_scope" in result["content"][0]["text"]
        )
    assert c.call("run_shell", command="ignored")["isError"]
    assert c.http.get("/api/state").status_code == 404
    assert c.http.get("/artifacts/paper-J-0000000000000000").status_code == 401
    assert (
        c.http.post("/mcp", headers={"origin": "https://evil.example"}).status_code
        == 403
    )


def test_approval(client):
    from StudyMCP.local import local_action

    jid = client.ok("generate_study_report", period="daily", end_date=today())["job_id"]
    assert not once(Replay(), True)
    assert client.ok("get_task_status", job_id=jid)["status"] == "awaiting_approval"
    assert client.call("approve_task", job_id=jid)["isError"]
    with tx() as db:
        local_action(db, "queue", {"action": "approve", "job_id": jid})
    assert once(Replay({"text": "已授权的模拟测试"}), True) == jid
    assert client.ok("get_task_status", job_id=jid)["status"] == "completed"
