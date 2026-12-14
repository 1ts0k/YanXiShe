import json
from pathlib import Path

from Backend.bank import Question, question
from Backend.learning import ERRORS, Mark, context
from Backend.store import check, job, one, path, rows, dump, today

IMPORT = """这是资料归档，不评分或推断本人独立性。题目 minutes 为预计解题时间，difficulty 为题目难度，两者由你评估，不是本人的作答数据。解析每页，区分知识、手写、原题和参考答案，不以抄写推定掌握。记录定义定理方法、推导及题目，精确定位出处。仅明确已学才写 learned，学习日期须有依据，未知分钟省略。需要另裁纯题图则待审。格式如下，方框为左上原点归一化坐标，@0 引用本次第一个节点。科目 HM高数 LA线代 PT概率 SS信号 EN英语 PO政治。
{"day":"YYYY-MM-DD","nodes":[{"subject":"HM","chapter":"章名","name":"考点名","learned":"YYYY-MM-DD"}],"notes":[{"node":"@0","kind":"公式","content":"正文","page":1,"box":[0.1,0.2,0.8,0.3]}],"questions":[{"page":1,"box":[0.1,0.3,0.8,0.4],"question":题目对象}],"logs":[{"subject":"HM","content":"学习内容","minutes":30,"topics":["@0"]}]}
notes.kind 仅定义、公式、定理、推导、方法、笔记、AI补充。题目 topic 用节点名，chapter 对齐。reference 仅原答案，handwriting 仅本人作答，solution 写独立详解。"""
DRAFT = """按 config 命题，依据真实候选、错误与权重。仅限 allowed 已学知识及方法，题目独立自然，不机械换数或拼接。按 scheduled 或当前日期判断 age，周一或月初起算。改编题独立计入陌生占比，其余分新旧，偏离给出 adjustment。考点用真实整数 ID。原题复现用 id 及 solution 代替 question。其他题必须给 question.solution 和 question.related 来源题号（AI原创可以空）。绝对禁止填写 question.reference、question.handwriting、question.pictures；答案全部只放 question.solution。不在题干给提示。严格满足总分、时间、题数与模式。输出 {"items":[{"mode":"模式名","age":"新或历史","points":10,"purpose":"设计目的","rubric":"逐分细则","question":题目对象}],"adjustment":"调整依据"} 。"""
BLIND = """只按题干盲解每一道题，给出完整独立推导与结果、条件、边界及反例检查。返回 {"solutions":[{"id":"题号","independent":"完整推导与检查"}]}。"""
COMPARE = """逐题比较独立解和拟答，复核条件、数学推导、边界反例、评分、难度、耗时和已学范围。无误用 已人工或AI复核，错误用 验证失败，存疑用 待人工确认。不得声称执行程序或形式化验证。返回 {"checks":[{"id":"题号","status":"状态","conditions":"条件","calculation":"数学验算过程","boundary":"特例及反例","rubric":"评分核对","scope":"范围难度及用时"}]}。"""
GRADE = (
    """逐页读整份答卷，按原顺序对应试题，兼容等价解法，逐分解释，按证据填写秒数及独立性。errors 仅允许 """
    + dump(ERRORS)
    + """，失分必须标错因。输出 {"marks":[逐题对象]}。逐题对象 Schema："""
    + dump(Mark.model_json_schema())
)
REPORT = """根据指定时间范围的真实数据生成中文学习分析、遗忘风险、可操作复习建议。缺记录标未知，不推测。不要输出答案、题解或评分细则。仅返回 {"text":"报告正文"}。"""


def prepare(c, jid, phase="main", solutions=None):
    j = job(c, jid)
    t = j["type"]
    query = j["query"]
    cfg = j["config"]
    data = {"today": today()}
    images = []
    if t in ("import_pdf", "grade_exam"):
        f = one(c, "select path,pages from files where id=?", query["file"])
        folder = Path(f["path"]).parent
        data["pages"] = json.loads(
            path(folder / "index.json").read_text(encoding="utf8")
        )
        images = [path(folder / f"{i + 1}.png") for i in range(f["pages"])]
    if t == "import_pdf":
        instruction = IMPORT
        data.update(
            study_date=query.get("day"),
            subject=query.get("subject"),
            document_type=query.get("document_type"),
        )
        catalog = context(c, jid)
        for k in ("nodes", "catalog"):
            data[k] = [
                r
                for r in catalog[k]
                if not query.get("subject") or r["subject"] == query["subject"]
            ]
    elif t == "generate_report":
        instruction = REPORT
        a, b = query["start_date"], query["end_date"]
        data.update(
            period=query,
            logs=rows(
                c,
                "select day,subject,minutes,content from logs where day between ? and ?",
                a,
                b,
            ),
            reports=rows(
                c,
                "select payload from daily_reports d where day between ? and ? and version=(select max(version) from daily_reports where day=d.day)",
                a,
                b,
            ),
            grades=rows(
                c,
                "select created,score,json_extract(config,'$.total') as total from exams where score is not null and substr(created,1,10) between ? and ?",
                a,
                b,
            ),
            attempts=rows(
                c,
                "select day,score,total,json_extract(detail,'$.errors') errors from attempts where day between ? and ?",
                a,
                b,
            ),
        )
    else:
        ctx = context(c, jid)
        qs = ctx["questions"]
        for q in qs:
            q.pop("origins", None)
            if t == "grade_exam":
                for field in (
                    "attempts",
                    "reference",
                    "handwriting",
                    "errors",
                    "related",
                    "purpose",
                    "source",
                    "level",
                    "last",
                    "due",
                    "stage",
                    "fingerprint",
                ):
                    q.pop(field, None)
            images.extend(path(p) for p in q.pop("pictures", []))
        data["questions"] = qs
        if t == "grade_exam":
            instruction = GRADE
            data["exam"] = ctx["exam"]
            data["answer_pages"] = f["pages"]
        elif t == "verify_questions":
            instruction = BLIND
            if phase == "compare":
                instruction = COMPARE
                data["solutions"] = solutions
                if query.get("source"):
                    src = job(c, query["source"])
                    data.update(
                        proposed=src["result"]["items"], scope=src["query"]["ranked"]
                    )
                else:
                    data["proposed"] = [
                        {k: q[k] for k in ("id", "reference", "solution", "rubric")}
                        for q in (question(c, i) for i in query["ids"])
                    ]
        else:
            check(t in ("generate_exam", "generate_variants"), "不支持")
            instruction = DRAFT
            allowed = query["allowed"]
            data.update(
                config=cfg,
                allowed=allowed,
                ranked=query["ranked"],
                edges=[
                    x for x in ctx["edges"] if x["a"] in allowed and x["b"] in allowed
                ],
                notes=[x for x in ctx["notes"] if x["node"] in allowed],
                history=[
                    r
                    for r in rows(
                        c,
                        "select created,score,config from exams where score is not null order by created desc limit 20",
                    )
                    if json.loads(r["config"])["subject"] == cfg["subject"]
                ],
            )
    if t in ("import_pdf", "generate_exam", "generate_variants"):
        schema = Question.model_json_schema()
        if t != "import_pdf":
            for k in (
                "handwriting",
                "reference",
                "pictures",
                "purpose",
                "rubric",
                "mode",
            ):
                schema["properties"].pop(k)
        instruction += " 题目对象 Schema：" + dump(schema)
    return {"instruction": instruction, "data": data}, images
