"""纯合成示例，无个人数据。"""

import os

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas

from Backend.store import BASE, archive, init, path, today, tx


def sample(file, title, lines):
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    cv = Canvas(str(file), pagesize=A4, invariant=1)
    cv.setFont("STSong-Light", 21)
    cv.drawString(55, 770, title)
    cv.line(55, 746, 530, 746)
    for idx, line in enumerate(lines):
        cv.setFont("STSong-Light", 14)
        cv.drawString(55, 700 - idx * 39, line)
    cv.save()


def seed():
    init()
    file = path("Inbox/example.pdf")
    sample(
        file,
        "高等数学   /   测试样本   2026-12-10",
        [
            "已学：多项式定积分、配方法求闭区间最值。学习时长 30 分钟。",
            "一、定积分",
            "计算从 0 到 x 的定积分，被积函数为 3t^2 - 2t + 1。",
            "参考答案：x^3 - x^2 + x。",
            "",
            "二、函数最值",
            "用配方法求函数 y = x^2 - 4x + 5 在 [0, 3] 上的最小值。",
            "我的解答：y = (x - 2)^2 + 1，最小值为 1。",
        ],
    )
    with tx() as c:
        return archive(c, file.name, file.read_bytes())["job"]


def answer(eid):
    file = path("Inbox/answer.pdf")
    sample(
        file,
        "模拟答卷   /   独立限时作答 8 分钟，未查看提示或答案",
        [
            "1. 积分等于 x^3 / 3 - x^2 + ax。",
            "当 x = 0，积分恒为 0。其余情况除以 x，得到",
            "x^2 / 3 - x + a >= 0。",
            "只用检查两个端点，代入 x = 0 和 x = 3，都有 a >= 0。",
            "答：a >= 0。",
        ],
    )
    with tx() as c:
        return archive(c, file.name, file.read_bytes(), eid, today())["job"]


if __name__ == "__main__":
    os.environ["STUDY_HOME"] = str(BASE / "Tests/run-read")
    print(seed())
