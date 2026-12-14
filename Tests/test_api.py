from datetime import date

from fastapi.testclient import TestClient

from Backend.app import app
from Backend.store import today


def test_api(home):
    with TestClient(app) as client:
        assert client.get("/api/state").json()["questions"] == []
        assert client.post("/api/backup").status_code == 403
        client.headers.update({"x-study": "local"})
        assert client.post(
            "/api/log", json=dict(day=today(), minutes=30, subject="HM", content="学习")
        ).is_success
        assert client.post("/api/job", json={"type": "generate_report"}).is_success
        r = client.get("/api/state").json()
        assert len(r["logs"]) == len(r["jobs"]) == 1
        assert all(date.fromisoformat(t["day"]).weekday() == 6 for t in r["schedule"])
        assert any(t["kind"] == "月测" for t in r["schedule"])
