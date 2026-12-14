import base64
import html
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

from Backend.bank import VERIFIED, node, question, topic_ids
from Backend.store import BASE, SUB, audit, check, dump, now, path

KATEX = BASE / "Frontend/node_modules/katex/dist"


def chromium(p):
    edge = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
    if edge.exists():
        return p.chromium.launch(channel="msedge")
    return p.chromium.launch()


def esc(text):
    return html.escape(str(text))


def image(pic):
    return (
        '<img src="data:image/png;base64,'
        + base64.b64encode(path(pic).read_bytes()).decode()
        + '">'
    )


def print_docs(folder, docs):
    folder.mkdir(parents=True, exist_ok=True)
    css = (KATEX / "katex.min.css").read_text(encoding="utf8")

    def inline(m):
        f = KATEX / m[1]
        return (
            "url(data:font/woff2;base64,"
            + base64.b64encode(f.read_bytes()).decode()
            + ")"
        )

    css = re.sub(r"url\((fonts/[^)]*?\.woff2)\)", inline, css)
    with sync_playwright() as p:
        browser = chromium(p)
        page = browser.new_page()
        page.route("**/*", lambda r: r.abort())
        page.emulate_media(media="print")
        for name, (title, info, body) in docs.items():
            page.set_content(
                """<!DOCTYPE html><meta charset="UTF-8"><style>"""
                + css
                + """
            @page{size:A4;margin:18mm 19mm 22mm}
            *{box-sizing:border-box}
            body{width:171mm;margin:0;color:#162237;font:12pt/1.85 "Microsoft YaHei","PingFang SC",sans-serif}
            h1{font-size:21pt;margin:0 0 4pt;letter-spacing:1pt}
            header{border-bottom:1.5pt solid #293d59;padding-bottom:12pt;margin-bottom:16pt;font-size:10pt;color:#40536c}
            section{break-inside:avoid;margin:0 0 18pt;white-space:pre-wrap;overflow-wrap:anywhere}
            strong{display:block;font-size:11pt;color:#28486d;margin-bottom:5pt}
            img{display:block;max-width:150mm;max-height:75mm;margin:4mm auto}
            .space{height:50mm;border-bottom:0.5pt dotted #becad9}
            .katex{font-size:1.12em}
            </style><h1>"""
                + esc(title)
                + "</h1><header>"
                + esc(info)
                + "</header>"
                + body
            )
            page.add_script_tag(path=str(KATEX / "katex.min.js"))
            page.add_script_tag(path=str(KATEX / "contrib/auto-render.min.js"))
            page.evaluate(r"""async () => {
              renderMathInElement(document.body,{trust:false,maxExpand:500,maxSize:10,
               delimiters:[{left:'$$',right:'$$',display:true},{left:'$',right:'$',display:false},
                         {left:'\\(',right:'\\)',display:false},{left:'\\[',right:'\\]',display:true}],
               errorCallback:(msg)=>{throw Error(msg)}});
              await document.fonts.ready;
              if([...document.querySelectorAll('section')].some(el=>el.scrollWidth>el.clientWidth+2))
                throw Error('公式过宽，请分行');
            }""")
            page.pdf(
                path=str(folder / (name + ".pdf")),
                format="A4",
                prefer_css_page_size=True,
                display_header_footer=True,
                header_template="<span></span>",
                footer_template='<div style="width:100%;font-size:10px;text-align:center;color:#607088"><span class="pageNumber"></span> / <span class="totalPages"></span></div>',
            )
        browser.close()


def publish(c, src):
    cfg = src["config"]
    items = src["result"]["items"]
    title = (
        SUB.get(cfg["subject"], cfg["subject"]) + " · " + cfg["category"] + "测试"
    ).replace("测测试", "测")
    info = f"{cfg['minutes']} 分钟　　满分 {cfg['total']} 分　　共 {len(items)} 题"
    sub = {
        "paper": "正式试卷",
        "solution": "标准答案",
        "rubric": "评分细则",
        "coverage": "考点覆盖",
        "sources": "来源及改编",
    }
    docs = {k: [title + " · " + v, info, ""] for k, v in sub.items()}
    docs["paper"][1] += "　　 姓名 ______________"
    for no, i in enumerate(items, 1):
        q = question(c, i["id"])
        check(q["verification"] in VERIFIED, "验证未完成")
        check(all(node(c, x)["learned"] for x in topic_ids(q)), "未确认知识点")
        body = {
            "paper": esc(q["body"])
            + "".join(image(pic) for pic in q["pictures"])
            + '<div class="space"></div>',
            "solution": esc(i["solution"]),
            "rubric": esc(i["rubric"]),
            "coverage": esc(
                i["age"]
                + "知识 · "
                + " / ".join(node(c, x)["name"] for x in topic_ids(q))
                + f" · 难度 {q['difficulty']} · 预计 {q['minutes']} 分钟"
            ),
            "sources": esc(
                " · ".join([q["id"], i["mode"], *q["related"]]) + "\n" + i["purpose"]
            ),
        }
        for key, v in body.items():
            docs[key][2] += (
                f"<section><strong>第 {no} 题　（{i['points']} 分）</strong>{v}</section>"
            )
    docs["coverage"][2] += (
        "<section>"
        + esc(
            "分值分配　"
            + "　".join(f"{k} {v}" for k, v in src["result"]["distribution"].items())
            + "　"
            + src["result"]["adjustment"]
        )
        + "</section>"
    )
    folder = (
        "Exams/"
        + {"周测": "Weekly", "月测": "Monthly", "专项": "Special"}[cfg["category"]]
        + "/"
        + src["id"]
    )
    print_docs(path(folder), docs)
    c.execute(
        "insert into exams(id,config,items,status,folder,created) values(?,?,?,'待作答',?,?)",
        (src["id"], dump(cfg), dump(items), folder, now()),
    )
    audit(c, "发布试卷", src["id"])
