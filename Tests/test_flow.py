import pytest

from Backend.bank import question
from Backend.store import one, rows, today, tx
from Tests.flow import exercise, submit


def finish(eid, qid, gid):
    m = dict(
        id=qid,
        score=5,
        seconds=480,
        independent=True,
        hint=False,
        viewed=False,
        timed=True,
        errors=["分类讨论不完整"],
        steps="积分正确，零点单独处理正确。仅代入两个端点后得 $a\\ge0$。",
        feedback="积分 3 分，零点与化简 2 分。漏掉内部顶点，最值和充要结论失 5 分。取 $a=0,x=1$ 即反例。",
        training="变动右端点，分类讨论顶点是否在区间内。",
        card="二次函数在区间上的最值如何求？比较端点及区间内顶点，开端点检查极限。",
    )
    report = submit(gid, dict(marks=[m]))
    assert report["buckets"]["陌生变式"] == [5, 10]
    with tx(False) as c:
        assert one(c, "select * from exams")["score"] == 5
        assert question(c, qid)["due"] == today()
        assert [n["level"] for n in rows(c, "select * from nodes")] == [1, 1]
        assert len(rows(c, "select * from changes")) == 3
    with pytest.raises(ValueError):
        submit(gid, dict(marks=[m]))
    return report


def test_full(home):
    finish(*exercise())
