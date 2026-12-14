from Backend.bank import add_node, insert
from Backend.learning import record
from Backend.store import rows, today, tx


def test_learning(home):
    with tx() as c:
        add_node(c, dict(subject="HM", chapter="导数", name="定义", learned=today()))
        data = dict(
            subject="HM",
            chapter="导数",
            topic="定义",
            kind="计算",
            body="求导",
            mode="AI原创",
            difficulty=3,
            minutes=2,
        )
        i = insert(c, data, today())
        m = dict(
            id=i,
            score=8,
            seconds=160,
            independent=True,
            hint=False,
            viewed=False,
            timed=True,
            errors=["计算错误"],
            steps="a",
            feedback="b",
            training="c",
            card="d",
        )
        assert record(c, m, 10, today())["level"] == 1
        assert record(c, m, 10, today())["action"] == "同错专项训练"
        m.update(score=10, hint=True)
        assert record(c, m, 10, today())["level"] == 2
        assert len(rows(c, "select * from changes")) == 6
