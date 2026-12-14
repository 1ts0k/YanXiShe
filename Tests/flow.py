"""保存本次 Codex 对示例的识别与推理，重跑时回放，不是自动 AI。"""

import os

import pymupdf
import sympy as sp

from Backend.bank import link, plan
from Backend.learning import context, process
from Backend.store import BASE, RUN, atomic, job, one, path, rows, transition, tx
from Tests.sample import answer, seed


def submit(jid, d):
    with tx() as c:
        transition(c, jid, RUN)
        return process(c, jid, d)


def exercise(skip_upload=False):
    jid = seed()
    day = "2026-12-10"
    n1 = dict(subject="HM", chapter="定积分", name="多项式定积分", learned=day)
    n2 = dict(subject="HM", chapter="函数最值", name="配方法求闭区间最值", learned=day)
    q1 = dict(
        subject="HM",
        chapter=n1["chapter"],
        topic=n1["name"],
        kind="计算",
        difficulty=1,
        minutes=3,
        body=r"计算 $\int_0^x (3t^2-2t+1)\,dt$。",
        reference="$x^3-x^2+x$",
        solution="逐项求原函数，再代入上下限，得 $x^3-x^2+x$。",
    )
    q2 = dict(
        subject="HM",
        chapter=n2["chapter"],
        topic=n2["name"],
        kind="计算",
        difficulty=1,
        minutes=3,
        body="用配方法求 $y=x^2-4x+5$ 在 $[0,3]$ 上的最小值。",
        handwriting="$y=(x-2)^2+1$，最小值为 1。",
        solution="顶点 $x=2$ 位于区间内，故最小值为 1。",
    )
    r = submit(
        jid,
        dict(
            day=day,
            nodes=[n1, n2],
            logs=[dict(subject="HM", content="多项式定积分、配方法求最值", minutes=30)],
            questions=[
                dict(page=1, box=[0.08, 0.19, 0.92, 0.32], question=q1),
                dict(page=1, box=[0.08, 0.37, 0.92, 0.51], question=q2),
            ],
        ),
    )
    a, b = r["nodes"]
    with tx() as c:
        link(c, a, b, "跨章节")
        cfg = dict(
            subject="数学",
            count=1,
            total=10,
            minutes=10,
            modes=["多题融合"],
            coverage=2,
            history=0,
            novel=100,
        )
        eid = plan(c, cfg)
        assert set(job(c, eid)["query"]["pool"]) == set(r["ids"])
    q = dict(
        subject="HM",
        chapter=n1["chapter"],
        topic=n1["name"],
        secondary=[b],
        related=r["ids"],
        body=r"设 $a\in\mathbb R$。若对任意 $x\in[0,3]$ 都有 $$\int_0^x(t^2-2t+a)\,dt\ge 0,$$ 求 $a$ 的取值范围。",
        kind="解答",
        difficulty=3,
        minutes=10,
        comprehensive=True,
        solution=r"积分为 $x(x^2/3-x+a)$。当 $x=0$ 时恒成立。对 $0<x\le 3$，除以正数 $x$，得 $$\frac13(x-\frac32)^2+a-\frac34\ge 0.$$ 顶点在区间内，故充要条件为 $a\ge\frac34$。",
    )
    item = dict(
        question=q,
        points=10,
        mode="多题融合",
        age="新",
        purpose="用变上限积分构造参数约束，检查除以变量的边界与内点极值。",
        rubric="正确积分 3 分，单独处理零点并等价化简 2 分，确定区间最小值 3 分，给出充要范围 2 分。",
    )
    draft_result = submit(eid, dict(items=[item]))
    vid = draft_result["verify"]
    with tx(False) as c:
        prompt = context(c, vid)["questions"][0]
        assert "solution" not in prompt
        assert not rows(c, "select * from exams")
    x, t, A = sp.symbols("x t a", real=True)
    f = sp.integrate(t**2 - 2 * t + A, (t, 0, x))
    bound = sp.cancel(A - f / x)
    mx = sp.maximum(bound, x, sp.Interval(0, 3))
    assert mx == sp.Rational(3, 4)
    assert (
        f.subs(x, 0) == 0
        and f.subs({A: 0, x: 1}) < 0
        and sp.simplify(f.subs(A, mx) - x * (2 * x - 3) ** 2 / 12) == 0
    )
    atomic(
        path("Reports/check.json"),
        dict(
            integral=str(f),
            lower_bound=str(bound),
            maximum=str(mx),
            identity=str(sp.factor(f.subs(A, mx))),
            sympy=sp.__version__,
        ),
    )
    qid = prompt["id"]
    v = dict(
        id=qid,
        status="已程序验算",
        conditions="实参数，闭区间，全称量词，积分变量均完整。",
        independent="代入 x=3/2 得必要条件 a≥3/4。临界值积分可分解为 x(2x−3)²/12，增大 a 只增加非负项，充分。",
        calculation="SymPy 积分后求下界函数最大值并验证临界恒等式。",
        boundary="零点恒成立，a=0 两端成立但 x=1 不成立。",
        rubric="积分、等价性、最值、结论分别 3、2、3、2 分，共 10 分。",
        scope="定积分与配方，难度 3，预计 10 分钟。",
        evidence="Reports/check.json",
    )
    submit(vid, dict(checks=[v]))
    with tx(False) as c:
        e = one(c, "select * from exams")
        folder = path(e["folder"])
        assert len(list(folder.glob("*.pdf"))) == 5
        with pymupdf.open(folder / "paper.pdf") as pdf:
            text = pdf[0].get_text()
            assert (
                "数学" in text
                and "顶点" not in text
                and "配方" not in text
                and qid not in text
            )
    return eid, qid, None if skip_upload else answer(eid)


if __name__ == "__main__":
    os.environ["STUDY_HOME"] = str(BASE / "Tests/run-example")
    print(exercise())
