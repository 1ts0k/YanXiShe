import pymupdf

from Backend.paper import print_docs


def test_print(tmp_path):
    print_docs(
        tmp_path,
        dict(
            paper=[
                "数学 · 专项测试",
                "90 分钟",
                "<section>求矩阵 $A=\\begin{pmatrix}1&2\\\\3&4\\end{pmatrix}$ 的秩。</section>",
            ]
        ),
    )
    with pymupdf.open(tmp_path / "paper.pdf") as doc:
        assert (
            len(doc) == 1
            and "求矩阵" in doc[0].get_text()
            and 594 < doc[0].rect.width < 596
        )
