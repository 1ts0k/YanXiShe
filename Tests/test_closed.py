from fastapi.testclient import TestClient

from Backend.app import app

from .flow import exercise
from .test_flow import finish


def test_closed(home):
    e, q, g = exercise()
    with TestClient(app) as client:
        st = client.get("/api/state").json()
        assert len(st["questions"]) == 2 and st["demo"] is False
        assert "items" not in st["exams"][0]
        assert client.get(f"/api/questions/{q}").status_code == 400
        assert client.get(f"/api/exam/{e}/paper").content.startswith(b"%PDF")
        for key in ("coverage", "sources", "solution", "rubric", "cards"):
            assert client.get(f"/api/exam/{e}/{key}").status_code == 400
        finish(e, q, g)
        assert client.get(f"/api/exam/{e}/solution").content.startswith(b"%PDF")
        assert client.get(f"/api/exam/{e}/cards").is_success
        assert client.get(f"/api/questions/{q}").json()["level"] == 1
