"""Run against an isolated temporary server. Never writes production data."""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

from Backend.paper import chromium
from Backend.store import BASE, one, tx
from Tests.sample import sample


def check_dashboard(page, dest):
    page.get_by_label("收起侧栏").click()
    page.get_by_label("展开侧栏").click()
    page.get_by_label("时长分布").click()
    page.get_by_text("学习时长分布", exact=True).wait_for()
    page.get_by_label("科目表格").click()
    page.get_by_label("下个月").click()
    page.get_by_text("今天", exact=True).click()
    today = page.locator('.dates [aria-current="date"]')
    today.wait_for()
    past = page.locator(".dates button").first
    day = past.get_attribute("aria-label").split()[0]
    past.click()
    page.get_by_text("记录当天学习").click()
    assert page.locator('dialog [name="day"]').input_value() == day
    page.keyboard.press("Escape")
    page.get_by_text("记录学习", exact=True).click()
    assert (
        page.locator('dialog [name="day"]').input_value()
        == today.get_attribute("aria-label").split()[0]
    )
    page.keyboard.press("Escape")
    for width in [320, 768, 1024, 1120]:
        page.set_viewport_size({"width": width, "height": 960})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if width == 768:
            page.screenshot(path=str(dest / "tablet.png"))
    page.set_viewport_size({"width": 1440, "height": 960})
    page.get_by_label("切换主题").click()
    page.screenshot(path=str(dest / "dashboard-dark.png"))
    page.get_by_label("切换主题").click()
    exam = page.locator(".dates button:has(.examDot)").first
    if exam.count():
        date, kind = exam.get_attribute("aria-label").split()
        exam.click()
        page.locator("dialog .datebox").click()
        assert page.get_by_label("计划日期").input_value() == date
        assert page.get_by_label("考试类型").input_value() == kind
        page.locator("aside").get_by_text("学习总览").click()


def inspect(home, example, fresh=False):
    if fresh:
        from .flow import exercise

        eid, qid, _ = exercise(skip_upload=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "Backend.app:app",
            "--port",
            str(port),
            "--log-level",
            "error",
        ],
        env=dict(os.environ, STUDY_HOME=str(home)),
    )
    dest = BASE / "Tests/run-ui"
    dest.mkdir(exist_ok=True)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/api/state").close()
                break
            except OSError:
                time.sleep(0.2)
        with sync_playwright() as p:
            b = chromium(p)
            page = b.new_page(
                viewport={"width": 1440, "height": 960}, color_scheme="light"
            )
            issues = []
            page.on("pageerror", lambda e: issues.append(str(e)))
            page.on(
                "console",
                lambda m: issues.append(m.text) if m.type == "error" else None,
            )
            page.goto(url)
            page.wait_for_selector("h1", timeout=6000)
            page.screenshot(
                path=str(dest / ("example.png" if example else "desktop.png"))
            )
            if not example:
                check_dashboard(page, dest)
            elif not fresh:
                page.get_by_label("时长分布").click()
                page.screenshot(path=str(dest / "distribution-example.png"))
                page.get_by_label("科目表格").click()
            for width in [1440, 390]:
                page.set_viewport_size({"width": width, "height": 900})
                for n in [
                    "学习总览",
                    "每日记录",
                    "每日复习",
                    "个人题库",
                    "知识图谱",
                    "智能出题",
                    "考试管理",
                    "学习分析",
                    "任务中心",
                    "系统设置",
                ]:
                    if width < 1100:
                        page.get_by_label("打开菜单").click()
                    page.locator("aside").get_by_text(n, exact=True).click()
                    page.locator("h1").get_by_text(n, exact=True).wait_for(timeout=4000)
                    if page.evaluate("document.documentElement.scrollWidth>innerWidth"):
                        issues.append("overflow " + n)
                    if n == "每日复习":
                        page.get_by_label("每日复习预算").wait_for(timeout=4000)
                        page.screenshot(path=str(dest / f"daily-review-{width}.png"))
                    if n == "任务中心" and not example:
                        page.get_by_text("检查 Codex 环境",exact=True).wait_for(timeout=3000)
                        page.screenshot(path=str(dest/f"bridge-{width}.png"))
                    if n == "学习总览" and width == 390 and not example:
                        page.screenshot(path=str(dest / "mobile.png"))
                    if n == "个人题库" and example and not fresh:
                        page.get_by_placeholder("搜索题干、编号或知识点").fill("配方")
                        page.locator(".question").first.click(timeout=3000)
                        page.get_by_role("dialog").get_by_label(
                            "关闭", exact=True
                        ).click()
                    if n == "考试管理" and example and not fresh:
                        page.screenshot(path=str(dest / f"exam{width}.png"))
            page.set_viewport_size({"width": 1280, "height": 850})
            page.get_by_label("切换主题").click()
            page.locator("aside").get_by_text("学习总览").click()
            page.screenshot(path=str(dest / "dark.png"))
            if fresh:
                from .test_flow import finish

                page.locator("aside").get_by_text("考试管理").click()
                page.reload()
                page.get_by_text("上传答卷", exact=True).click(timeout=6000)
                sample(home / "answer.pdf", "模拟答卷", ["测试上传"])
                answer_dialog = page.get_by_role("dialog", name="上传答卷")
                answer_dialog.locator("input[type=file]").set_input_files(
                    str(home / "answer.pdf")
                )
                answer_dialog.get_by_role("button", name="归档并创建批改任务", exact=True).click()
                page.get_by_text("答卷批改", exact=True).wait_for(timeout=6000)
                with tx(False) as c:
                    gid = one(c, "select id from jobs where type='grade_exam'")["id"]
                finish(eid, qid, gid)
                page.reload()
                page.locator("aside").get_by_text("考试管理").click()
                page.get_by_text("标准答案", exact=True).wait_for(timeout=6000)
                sample(home / "retest.pdf", "模拟复测", ["独立复测上传测试"])
                page.get_by_text("导入资料", exact=True).click()
                dialog = page.get_by_role("dialog", name="导入资料")
                dialog.locator('input[type=file]').set_input_files(str(home / "retest.pdf"))
                dialog.locator('[name="submission_type"]').select_option("attempt")
                dialog.locator('[name="question_id"]').fill(qid)
                dialog.locator('[name="activity_type"]').select_option("independent_retest")
                dialog.locator('[name="independence"]').select_option("independent")
                for field in ("hint_used", "answer_viewed"):
                    flag = dialog.locator(f'[name="{field}"]')
                    assert flag.input_value() == ""
                    flag.select_option("0")
                dialog.get_by_role("button", name="保存上传", exact=True).click()
                dialog.wait_for(state="hidden", timeout=8000)
                with tx(False) as c:
                    retest = one(c, "select * from study_attempts where question_id=?", qid)
                    assert retest["activity_type"] == "independent_retest"
                    assert retest["hint_used"] == retest["answer_viewed"] == 0
            if not example:
                page.get_by_text("记录学习", exact=True).click()
                page.locator("textarea").fill("测试记录")
                page.get_by_text("保存学习记录").click()
                page.get_by_text("测试记录").wait_for(timeout=3000)
                page.locator("aside").get_by_text("学习总览").click()
                page.get_by_label("时长分布").click()
                page.get_by_text("100%", exact=True).wait_for(timeout=3000)
                page.locator('.dates [aria-current="date"]').click()
                page.locator("dialog").get_by_text("测试记录").wait_for(timeout=3000)
                page.get_by_text("查看每日记录").click()
                assert page.locator('input[type="date"]').input_value()
                sample(home / "test.pdf", "测试", ["测试 PDF"])
                page.get_by_text("导入资料", exact=True).click()
                upload_dialog = page.get_by_role("dialog", name="导入资料")
                upload_dialog.get_by_role("button", name="保存上传").wait_for(timeout=4000)
                upload_dialog.locator('[name="processing_mode"]').select_option("queue")
                upload_dialog.locator("input[type=file]").set_input_files(str(home / "test.pdf"))
                upload_dialog.get_by_role("button", name="保存上传").click()
                upload_dialog.wait_for(state="hidden", timeout=8000)
                page.locator("aside").get_by_text("任务中心").click()
                page.get_by_text("资料识别", exact=True).wait_for(timeout=8000)
                page.locator("aside").get_by_text("知识图谱").click()
                page.get_by_text("知识点", exact=True).click()
                page.locator("[name=chapter]").fill("函数")
                page.locator("[name=name]").fill("单调性")
                page.locator("[name=learned]").fill("2026-12-10")
                page.get_by_text("保存知识点").click()
                page.locator(".graph b").wait_for(timeout=3000)
                page.locator("aside").get_by_text("智能出题").click()
                assert not page.get_by_text("创建 Codex 任务").is_disabled()
            b.close()
            assert not issues, issues
    finally:
        server.terminate()
        server.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        inspect(Path(d), False)
    with tempfile.TemporaryDirectory() as d:
        os.environ["STUDY_HOME"] = d
        inspect(Path(d), True, True)
    if (BASE / "Tests/run-example/Database/study.sqlite3").exists():
        with tempfile.TemporaryDirectory(dir=BASE / "Tests", prefix="run-ui-") as d:
            shutil.copytree(BASE / "Tests/run-example", d, dirs_exist_ok=True)
            inspect(Path(d), True)
    print("UI OK")
