import pytest

from Backend.learning import process
from Backend.store import DONE, REVIEW, RUN, job, one, rows, today, transition, tx

from .sample import seed


def test_review(home):
    jid = seed()
    with tx() as c:
        transition(c, jid, RUN)
        assert process(c, jid, {"uncertain": "请核对页码"}) == REVIEW
        assert not rows(c, "select * from nodes")
        transition(c, jid, RUN)
    obj = {
        "day": today(),
        "nodes": [dict(subject="HM", chapter="积分", name="定积分")],
        "notes": [
            {
                "node": "@0",
                "kind": "笔记",
                "content": "测试资料",
                "page": 2,
                "box": [0, 0, 1, 1],
            }
        ],
    }
    with pytest.raises(ValueError), tx() as c:
        process(c, jid, obj)
    with tx() as c:
        assert not rows(c, "select * from nodes")
        obj["notes"][0]["page"] = 1
        process(c, jid, obj)
        assert one(c, "select * from notes")["content"] == "测试资料"
        assert job(c, jid)["status"] == DONE
