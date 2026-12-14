import pytest

from Backend.bank import add_node, draft, plan, verify
from Backend.store import job, rows, today, tx


def test_limits(home):
    with tx() as c:
        n = add_node(c, dict(subject="LA", chapter="矩阵", name="秩"))
        cfg = dict(
            subject="数学",
            count=1,
            total=100,
            minutes=90,
            modes=["AI原创"],
            novel=100,
            history=0,
        )
        with pytest.raises(ValueError):
            plan(c, cfg)
        add_node(c, dict(subject="LA", chapter="矩阵", name="秩", learned=today()))
        j = job(c, plan(c, cfg))
        assert j["query"]["allowed"] == [n]
        q = dict(
            subject="LA",
            chapter="矩阵",
            topic="秩",
            kind="计算",
            body="求 $I_2$ 的秩",
            solution="2",
            difficulty=1,
            minutes=1,
        )
        i = dict(
            question=q,
            mode="AI原创",
            purpose="检查定义",
            age="新",
            rubric="正确 100 分",
            points=100,
        )
        r = draft(c, j, dict(items=[i]))
        v = job(c, r["verify"])
        qid = r["items"][0]["id"]
        with pytest.raises(ValueError):
            verify(c, v, dict(checks=[dict(id=qid, status="已程序验算")]))
        assert not verify(c, v, dict(checks=[dict(id=qid, status="验证失败")]))
        assert not rows(c, "select * from exams")
