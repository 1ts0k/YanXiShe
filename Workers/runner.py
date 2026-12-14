import argparse
import json
import time

from Backend.learning import process
from Backend.store import FAIL, REVIEW, atomic, check, init, job, path, tx
from Workers.executor import CodexCLI, CodexSDK
from Workers.queue import claim, finish, heartbeat, owned, service
from Workers.tasks import prepare


def once(executor, require_approval=False):
    lease = claim(require_approval)
    if not lease:
        return None
    jid, wid, timeout = lease
    start = time.monotonic()

    def pulse(stage=None, step=None):
        if time.monotonic() - start > timeout:
            raise TimeoutError
        if path("Database/worker.stop").exists():
            raise RuntimeError("STOPPED")
        heartbeat(jid, wid, stage, step)

    def invoke(phase, solutions=None):
        with tx(False) as c:
            ctx, images = prepare(c, jid, phase, solutions)
        if len(images) > 24 or len(json.dumps(ctx, ensure_ascii=False)) > 175000:
            return {"uncertain": "上下文超过安全上限，请人工分批核对"}
        pulse(phase, "prepared" if phase == "main" else "blind_solved")
        result = executor.execute(ctx, images, pulse)
        atomic(path(f"Jobs/Workspaces/{jid}/{wid}/{phase}.json"), result)
        return result

    try:
        with tx(False) as c:
            j = job(c, jid)
        d = invoke("main")
        if j["type"] == "verify_questions" and not d.get("uncertain"):
            answers = {a["id"]: a["independent"] for a in d["solutions"]}
            check(
                set(answers) == set(j["query"]["ids"])
                and all(v.strip() for v in answers.values()),
                "盲解不完整",
            )
            d = invoke("compare", answers)
            for a in d.get("checks", []):
                check(
                    a["status"]
                    in ("已人工或AI复核", "验证失败", "待人工确认", "待验证"),
                    "不可冒充程序验算",
                )
                a["independent"] = answers[a["id"]]
        pulse("validating", "response_saved")
        with tx() as c:
            if not owned(c, jid, wid):
                raise RuntimeError("LEASE_LOST")
            if not d.get("uncertain"):
                if j["type"] == "generate_report":
                    check(set(d) == {"text"}, "无权变更题库")
                if j["type"] == "import_pdf":
                    q = j["query"]
                    check(
                        not q.get("day") or d.get("day", q["day"]) == q["day"],
                        "日期冲突",
                    )
                    for item in [
                        *d.get("nodes", []),
                        *d.get("logs", []),
                        *[x["question"] for x in d.get("questions", [])],
                    ]:
                        check(
                            not q.get("subject") or item["subject"] == q["subject"],
                            "科目冲突",
                        )
                        check(not item.get("pictures"), "图片待审核")
                if j["type"] in ("generate_exam", "generate_variants"):
                    check(
                        all(
                            not i.get("question", {}).get("pictures")
                            for i in d["items"]
                        ),
                        "图片待审核",
                    )
                if j["type"] == "grade_exam":
                    for m in d["marks"]:
                        check(
                            all(
                                type(m.get(k)) is bool
                                for k in ("timed", "independent", "hint", "viewed")
                            )
                            and type(m.get("seconds")) is int,
                            "缺少作答证据",
                        )
            result = process(c, jid, d)
            c.execute(
                "update dispatch set completed_steps=json_insert(completed_steps,'$[#]',?) where job_id=?",
                ("review" if result == REVIEW else "committed", jid),
            )
    except Exception as exc:
        code = (
            "TIMEOUT"
            if isinstance(exc, TimeoutError)
            else "INVALID_JSON"
            if isinstance(exc, json.JSONDecodeError)
            else "VALIDATION_FAILED"
        )
        if str(exc) in (
            "LOGIN_REQUIRED",
            "QUOTA",
            "NETWORK",
            "RATE_LIMIT",
            "CODEX_EXIT",
            "CLI_INCOMPATIBLE",
            "STOPPED",
        ):
            code = str(exc)
        with tx() as c:
            if owned(c, jid, wid):
                finish(c, jid, FAIL, code)
    return jid


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-cloud", action="store_true", required=True)
    parser.add_argument("--sdk", action="store_true")
    parser.add_argument("--once", action="store_true")
    parser.add_argument(
        "--schedule", action="store_true", help="周六 22:00 至午夜创建次日任务"
    )
    parser.add_argument(
        "--zone", choices=["Asia/Taipei", "Asia/Shanghai"], default="Asia/Taipei"
    )
    parser.add_argument(
        "--require-approval", action="store_true", help="每个任务都需先在本机确认"
    )
    args = parser.parse_args()
    last_schedule = None
    init()
    marker = path("Database/worker.stop")
    marker.unlink(missing_ok=True)
    executor = CodexSDK() if args.sdk else CodexCLI()
    while not marker.exists():
        with tx() as c:
            service(c, "worker", {"executor": "SDK" if args.sdk else "CLI"})
        if args.schedule:
            from datetime import datetime, timezone
            from Workers.schedule import schedule

            dt = datetime.now(timezone.utc)
            if (dt.date(), dt.hour) != last_schedule:
                schedule(dt, args.zone)
                last_schedule = (dt.date(), dt.hour)
        jid = once(executor, args.require_approval)
        if args.once:
            break
        if not jid:
            time.sleep(3)
    with tx() as c:
        c.execute("delete from services where name='worker'")


if __name__ == "__main__":
    main()
