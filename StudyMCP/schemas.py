"""The registry is also the source of exported contracts and least-privilege policy."""

import json
from pathlib import Path
from Backend.bank import MODES
from Backend.store import SUB


def obj(**props):
    return dict(type="object", properties=props, additionalProperties=False)


def arr(item, limit=100):
    return dict(type="array", items=item, minItems=1, maxItems=limit, uniqueItems=True)


def enum(*values):
    return dict(type="string", enum=list(values))


def num(lo=0, hi=100):
    return dict(type="integer", minimum=lo, maximum=hi)


def text(n=500):
    return dict(type="string", minLength=1, maxLength=n)


S = text()
B = {"type": "boolean"}
D = dict(type="string", format="date", pattern=r"^\d{4}-\d\d-\d\d$")
SUBJECT = enum(*SUB)
ID = dict(type="string", pattern="^J-[0-9a-f]{16}$")
FID = dict(type="string", pattern="^[a-f0-9]{64}$")
Q = dict(type="string", pattern="^(HM|LA|PT|SS|EN|PO)-[0-9A-F]{12}$")
N = num(1, 2147483647)
FILE = obj(
    download_url=text(8192), file_id=text(256), mime_type=text(128), file_name=text(160)
)
FILE["required"] = ["download_url", "file_id"]
PAGE = dict(
    limit={**num(1, 100), "default": 30}, offset={**num(0, 1000000), "default": 0}
)
RANGE = dict(start_date=D, end_date=D, subject=SUBJECT)
TOOLS = {}
LIST = {"type": "array", "items": {"type": "object"}}
DATA = {"type": "object"}
NULLSTR = {"type": ["string", "null"]}
T = dict(
    job_id=ID,
    status=S,
    task_type=S,
    current_stage=S,
    created_at=S,
    started_at=NULLSTR,
    finished_at=NULLSTR,
    completed_steps={"type": "array", "items": S},
    retry_count=num(),
    awaiting_review=B,
    error_code=NULLSTR,
    error_message=NULLSTR,
    next_job_id=NULLSTR,
    artifact_ids={"type": "array", "items": S},
)
U = dict(
    source_ids={"type": "array", "items": FID},
    accepted_files=LIST,
    duplicate_files=LIST,
    rejected_files=LIST,
    job_id=NULLSTR,
    job_ids={"type": "array", "items": ID},
    status=S,
)
A = dict(artifact_id=S, mime_type=S, size=N, sha256=FID, delivery=S)
WRITE = set()
WIDGET_URI = "ui://study/transfer-v1.html"
ARTIFACT_ID = dict(type="string", pattern="^(paper|grade|report)-J-[0-9a-f]{16}$")
CHUNK_SIZE = 1024**2
WIDGET_LIMIT = 48 * CHUNK_SIZE


def add(name, scope, title, props=None, required="", out=None, write=False):
    schema = obj(**(props or {}))
    schema["required"] = required.split()
    fields = out or {"items": LIST}
    output = obj(**fields)
    output["required"] = list(fields)
    if write:
        WRITE.add(name)
    scopes = scope.split()
    auth = [dict(type="oauth2", scopes=scopes)]
    meta = {"securitySchemes": auth}
    if name.startswith("upload_"):
        meta["openai/fileParams"] = ["files"]
    if name in ("open_study_uploader", "get_exam_paper", "get_artifact"):
        meta.update(
            {
                "ui": {"resourceUri": WIDGET_URI, "visibility": ["model"]},
                "openai/outputTemplate": WIDGET_URI,
            }
        )
    elif name == "read_artifact_chunk":
        meta.update(
            {
                "ui": {"visibility": ["app"]},
                "openai/visibility": "private",
                "openai/widgetAccessible": True,
            }
        )
    elif name.startswith("upload_"):
        meta.update(
            {"ui": {"visibility": ["model", "app"]}, "openai/widgetAccessible": True}
        )
    else:
        meta["ui"] = {"visibility": ["model"]}
    TOOLS[name] = dict(
        name=name,
        description=title,
        inputSchema=schema,
        outputSchema=output,
        annotations=dict(
            readOnlyHint=not write,
            destructiveHint=name == "cancel_task",
            idempotentHint=name not in ("retry_task", "cancel_task"),
            openWorldHint=name.startswith("upload_"),
        ),
        securitySchemes=auth,
        _meta=meta,
    )


add(
    "open_study_uploader",
    "sources:upload",
    "在聊天中打开文件选择器。仅显示表单，需用户选文件并确认。交卷传 exam_id，普通资料可预填日期及科目。",
    dict(exam_id=ID, study_date=D, subject=SUBJECT),
    out=dict(
        mode=enum("study", "exam"),
        exam_id={"anyOf": [ID, {"type": "null"}]},
        study_date={"anyOf": [D, {"type": "null"}]},
        subject={"anyOf": [SUBJECT, {"type": "null"}]},
    ),
)
add(
    "read_artifact_chunk",
    "artifacts:read",
    "仅供保存组件按顺序读取已授权产物，按文件摘要核对版本。",
    dict(
        artifact_id=ARTIFACT_ID,
        sha256=FID,
        index=num(0, WIDGET_LIMIT // CHUNK_SIZE - 1),
    ),
    "artifact_id sha256 index",
    dict(
        artifact_id=ARTIFACT_ID,
        sha256=FID,
        index=num(0, 47),
        size=num(1, CHUNK_SIZE),
        last=B,
    ),
)
add(
    "upload_study_files",
    "sources:upload",
    "用户授权后保存原始附件。默认建解析任务，学习日期须有依据。",
    dict(
        files=arr(FILE, 8),
        study_date=D,
        subject=SUBJECT,
        document_type=text(60),
        auto_import={**B, "default": True},
    ),
    "files",
    U,
    True,
)
add(
    "upload_exam_answer",
    "sources:upload grading:create",
    "交卷并绑定已有考试。整卷合为一份附件。",
    dict(files=arr(FILE, 1), exam_id=ID, auto_grade={**B, "default": True}),
    "files exam_id",
    U,
    True,
)
add(
    "list_study_sources",
    "sources:read",
    "归档资料和识别状态",
    dict(**PAGE, subject=SUBJECT),
)
add(
    "get_source_detail",
    "sources:read",
    "查看归档、知识点及关联题号",
    dict(source_id=FID),
    "source_id",
    dict(source=DATA),
)
add(
    "import_study_pdf",
    "sources:upload",
    "为已保存的资料创建解析任务，已有任务返回原编号。",
    dict(source_id=FID, study_date=D),
    "source_id",
    T,
    True,
)
add(
    "get_daily_report",
    "study:read",
    "查询指定日期的分科日志、练习及汇报",
    dict(date=D),
    "date",
    dict(report=DATA),
)
add(
    "get_study_summary",
    "study:read",
    "查询区间时长、学习天数和缺失记录",
    RANGE,
    "start_date end_date",
    dict(summary=DATA),
)
add(
    "get_study_progress",
    "study:read",
    "各科学习章节及待评估节点",
    dict(subject=SUBJECT, **PAGE),
)
for name, title in [
    ("get_weak_points", "薄弱知识与失分依据"),
    ("get_mastery_report", "掌握等级和历次变化"),
    ("get_due_reviews", "按间隔安排的到期题与知识点"),
]:
    add(name, "mastery:read", title, dict(subject=SUBJECT, **PAGE))
add("get_study_plan", "study:read", "已保存的备考目标及次日计划", out=dict(plan=DATA))
rec = obj(
    subject=SUBJECT,
    minutes=num(0, 1440),
    content=text(2000),
    card_reviews=num(0, 9999),
    chapters=arr(S),
    knowledge_points=arr(S),
)
rec["required"] = ["subject"]
add(
    "submit_daily_report",
    "study:write",
    "追加每日汇报，修订保留版本。完成率用 0 到 100。未知字段省略。",
    dict(
        study_date=D,
        live_study_status=enum("已直播", "未直播", "未知"),
        effective_study_minutes=num(0, 1440),
        subject_records=arr(rec, 6),
        completed_tasks=arr(S),
        unfinished_tasks=arr(S),
        plan_completion=num(),
        non_study_phone_minutes=num(0, 1440),
        focus_quality=S,
        difficulties=S,
        archive_status=S,
        tomorrow_plan=text(2000),
        procrastination=S,
    ),
    "study_date",
    dict(version=N, study_date=D, duplicate=B),
    True,
)
add(
    "get_accountability_summary",
    "study:read",
    "学习趋势、直播、手机使用和连续天数",
    dict(start_date=D, end_date=D),
    "start_date end_date",
    dict(summary=DATA),
)
add(
    "generate_study_report",
    "reports:create study:read",
    "按日、周或月创建学习分析任务",
    dict(period=enum("daily", "weekly", "monthly"), end_date=D),
    "period end_date",
    T,
    True,
)
add(
    "search_questions",
    "questions:read",
    "按题干、科目、考点与作答史检索公开题目，无答案。",
    dict(
        subject=SUBJECT,
        chapter=S,
        knowledge_point_id=N,
        keyword=S,
        difficulty=num(1, 5),
        mastery_level=num(0, 5),
        error_type=S,
        first_study_date=D,
        last_review_date=D,
        source_type=S,
        sort=enum("due", "first", "last", "difficulty"),
        descending=B,
        **PAGE,
    ),
)
add(
    "get_question_detail",
    "questions:read",
    "查看题干、考点和作答摘要，不提供解答。",
    dict(question_id=Q),
    "question_id",
    dict(question=DATA),
)
add(
    "get_related_questions",
    "questions:read",
    "查看同考点、相关变式和综合题",
    dict(question_id=Q, **PAGE),
    "question_id",
)
add(
    "get_knowledge_relations",
    "questions:read",
    "节点前置依赖及跨章关系",
    dict(knowledge_point_id=N, **PAGE),
    "knowledge_point_id",
)
COMMON = dict(
    question_count=num(1, 100),
    difficulty=text(150),
    learned_scope_only={"const": True, "type": "boolean"},
    allow_cross_chapter=B,
)
add(
    "generate_variants",
    "exams:create questions:read",
    "基于指定题目异步改编并盲验",
    dict(question_ids=arr(Q), variant_modes=arr(enum(*MODES[1:])), **COMMON),
    "question_ids variant_modes question_count",
    T,
    True,
)
add(
    "generate_exam",
    "exams:create",
    "按已学范围创建个性化考试，周月测限数学或 SS，比例按百分数。",
    dict(
        exam_type=enum("周测", "月测", "专项"),
        subject=enum(*SUB, "数学"),
        exam_date=D,
        duration_minutes=num(1, 360),
        total_score={**num(1, 1000), "default": 100},
        knowledge_point_ids=arr(N),
        weak_point_priority=B,
        new_knowledge_ratio=num(),
        historical_knowledge_ratio=num(),
        novel_question_ratio=num(),
        excluded_question_ids=arr(Q),
        variant_modes=arr(enum(*MODES)),
        **(COMMON | dict(question_count={**num(1, 100), "default": 5})),
    ),
    "exam_type subject exam_date",
    T,
    True,
)
add(
    "verify_questions",
    "exams:create questions:read",
    "创建独立盲解与复核任务",
    dict(question_ids=arr(Q)),
    "question_ids",
    T,
    True,
)
add("list_exams", "exams:read", "考试和公开状态", PAGE)
add(
    "get_exam_detail",
    "exams:read",
    "查询考试日期、时长、总分与状态",
    dict(exam_id=ID),
    "exam_id",
    dict(exam=DATA),
)
add(
    "get_exam_paper",
    "exams:read artifacts:read",
    "获取已验证的无答案试卷 PDF",
    dict(exam_id=ID),
    "exam_id",
    A,
)
add(
    "grade_exam",
    "grading:create",
    "批改与考试绑定的整份答卷",
    dict(exam_id=ID, source_id=FID),
    "exam_id source_id",
    T,
    True,
)
for name, title in [
    ("get_exam_results", "逐题、考点、用时和等级变化"),
    ("get_exam_analysis", "诊断、历史对比及复习建议"),
]:
    add(name, "exams:read", title, dict(exam_id=ID), "exam_id", dict(report=DATA))
add(
    "get_task_status",
    "jobs:read",
    "查询真实任务状态及下一任务",
    dict(job_id=ID),
    "job_id",
    T,
)
add(
    "get_task_result",
    "jobs:read",
    "查询安全的任务结果摘要，不含答案",
    dict(job_id=ID),
    "job_id",
    dict(task=obj(**T), result=DATA),
)
add("list_tasks", "jobs:read", "查询队列，可按英文状态筛选", dict(status=S, **PAGE))
for name, sc, title in [
    ("cancel_task", "jobs:cancel", "取消待执行或受管执行中的任务"),
    ("retry_task", "jobs:retry", "重试失败或中断的任务，最多三次"),
]:
    add(name, sc, title, dict(job_id=ID), "job_id", T, True)
add(
    "list_artifacts",
    "artifacts:read",
    "按考试或任务查询可获取的产物",
    dict(job_id=ID, exam_id=ID, **PAGE),
)
add(
    "get_artifact",
    "artifacts:read",
    "用产物编号获取公开试卷或已解锁报告",
    dict(artifact_id=ARTIFACT_ID),
    "artifact_id",
    A,
)
add("get_pending_reviews", "reviews:read", "待人工确认的任务。确认仅限本地。", PAGE)
SCOPES = sorted(
    {s for spec in TOOLS.values() for s in spec["securitySchemes"][0]["scopes"]}
)
if __name__ == "__main__":
    Path("docs/MCP/tools.json").write_text(
        json.dumps(list(TOOLS.values()), ensure_ascii=False, indent=2), encoding="utf8"
    )
