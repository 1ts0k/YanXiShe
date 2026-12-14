"""本地受控入口。以项目根目录为当前目录执行 python -m Scripts.study。"""

import argparse
import json
from pathlib import Path

from Backend.learning import context, process
from Backend.store import (
    DONE,
    FAIL,
    RUN,
    archive,
    backup,
    check,
    init,
    job,
    path,
    restore,
    root,
    rows,
    transition,
    tx,
)


class Executor:
    def execute(self, context: dict) -> dict:
        raise NotImplementedError("尚未授权 AI 执行器，请人工启动 Codex")


def run(a):
    init()
    cmd = a.cmd
    if cmd == "backup":
        return backup()
    if cmd == "restore":
        check(a.confirm, "停服后附加 --confirm")
        return restore(a.id)
    with tx(cmd not in ("status", "show", "context")) as c:
        if cmd == "status":
            return {
                "root": str(root()),
                "schema": c.execute("pragma user_version").fetchone()[0],
                "latest": rows(c, "select * from logs order by day desc limit 5"),
                "jobs": rows(
                    c, "select id,type,status,error from jobs where status!=?", DONE
                ),
                "questions": rows(c, "select count(*) as count from questions"),
            }
        if cmd == "show":
            return job(c, a.id)
        if cmd == "context":
            return context(c, a.id)
        if cmd == "claim":
            transition(c, a.id, RUN)
            return context(c, a.id)
        if cmd in ("submit", "fail"):
            check(
                not c.execute(
                    "select 1 from dispatch where job_id=? and worker_id is not null",
                    (a.id,),
                ).fetchone(),
                "受管任务请先等待 Worker 结束",
            )
        if cmd == "fail":
            check(a.extra, "请给出原因")
            transition(c, a.id, FAIL, error=a.extra)
        if cmd == "submit":
            return process(
                c, a.id, json.loads(Path(a.extra).read_text(encoding="utf-8-sig"))
            )
        if cmd == "inbox":
            return [
                archive(c, p.name, p.read_bytes())
                for p in path("Inbox").iterdir()
                if p.is_file()
                and not p.is_symlink()
                and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".pdf")
            ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "cmd",
        choices="status show context claim fail submit backup restore inbox".split(),
    )
    parser.add_argument("id", nargs="?")
    parser.add_argument("extra", nargs="?")
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args), ensure_ascii=False, indent=2))
