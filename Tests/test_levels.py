from datetime import date, timedelta
from Backend.bank import add_node, insert, question
from Backend.learning import record
from Backend.store import today, tx


def test_levels(home):
    with tx() as c:
        start = (date.today() - timedelta(days=8)).isoformat()
        add_node(c, dict(subject="HM", chapter="积分", name="定积分", learned=start))
        q = insert(
            c,
            dict(
                subject="HM",
                chapter="积分",
                topic="定积分",
                kind="计算",
                body="示例综合题",
                difficulty=3,
                mode="AI原创",
                minutes=10,
                comprehensive=True,
            ),
            start,
        )
        m = dict(
            id=q,
            score=10,
            seconds=300,
            independent=True,
            hint=False,
            viewed=False,
            timed=True,
            errors=[],
            steps="过程",
            feedback="说明",
            training="复测",
            card="卡片",
        )
        assert question(c, q)["level"] is None
        assert record(c, m, 10, start)["level"] == 4
        assert record(c, m, 10, today())["level"] == 5
        assert record(c, {**m, "viewed": True}, 10, today())["level"] == 1
        assert record(c, {**m, "seconds": 800}, 10, today())["level"] == 3
