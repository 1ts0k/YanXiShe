"""Offline: use a simulated window.openai and real authenticated MCP app."""

import base64
import hashlib
from pathlib import Path
from playwright.sync_api import sync_playwright
from Backend.paper import chromium
from Backend.store import rows, tx, path, today
from StudyMCP.schemas import WIDGET_URI, CHUNK_SIZE
from Tests.MCP.test_bridge import client as client, Replay
from Workers.runner import once


def test_resource_discovery(client):
    c = client
    del c.http.headers["Authorization"]
    r = c.send("resources/list").json()["result"]["resources"]
    assert [str(i["uri"]) for i in r] == [WIDGET_URI]
    ui = c.send("resources/read", uri=WIDGET_URI).json()["result"]["contents"][0]
    assert ui["mimeType"] == "text/html;profile=mcp-app"
    assert ui["_meta"]["ui"]["csp"]["connectDomains"] == []
    assert "error" in c.send("resources/read", uri="file:///not-allowed").json()
    assert (
        c.send("tools/call", name="open_study_uploader", arguments={}).status_code
        == 401
    )
    c.auth(scope="sources:upload")
    assert c.call("open_study_uploader", exam_id="J-" + "a" * 16)["isError"]
    assert c.ok("open_study_uploader")["mode"] == "study"


def test_chunks(client):
    c = client
    c.policy.public_download = False
    content = "中" * (4 * CHUNK_SIZE // 3 + 17)
    jid = c.ok("generate_study_report", period="daily", end_date=today())["job_id"]
    assert once(Replay({"text": content})) == jid
    aid = "report-" + jid
    first = c.call("get_artifact", artifact_id=aid)
    assert (
        len(first["content"]) == 1
        and first["structuredContent"]["delivery"] == "widget_chunks"
    )
    digest = hashlib.sha256(content.encode()).hexdigest()

    def fetch(index, sha=digest):
        return c.call("read_artifact_chunk", artifact_id=aid, sha256=sha, index=index)

    assert fetch(0, "0" * 64)["isError"]
    assert fetch(5)["isError"]
    pieces = []
    for i in range(5):
        r = fetch(i)
        assert not r["isError"] and r["structuredContent"]["last"] == (i == 4)
        assert "studyChunk" not in str(r["content"])
        pieces.append(base64.b64decode(r["_meta"]["studyChunk"]))
    assert b"".join(pieces) == content.encode()
    c.auth(scope="jobs:read")
    assert fetch(0)["isError"]


def test_widget(client, monkeypatch, home):
    c = client
    html = c.send("resources/read", uri=WIDGET_URI).json()["result"]["contents"][0][
        "text"
    ]
    data = (Path(__file__).parent / "evidence/input.pdf").read_bytes()
    monkeypatch.setattr("StudyMCP.files.download", lambda url, hosts: data)
    with sync_playwright() as pw:
        browser = chromium(pw)
        page = browser.new_page(viewport={"width": 360, "height": 680})
        page.set_default_timeout(5000)
        page.route(
            "**/*", lambda route: route.fulfill(content_type="text/html", body=html)
        )
        calls = []
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def call_tool(name, args):
            calls.append(name)
            return c.call(name, **args)

        page.expose_function("callStudy", call_tool)
        page.add_init_script("""window.openai={
          callTool:window.callStudy,
          selectFiles:async()=>[{fileId:'fake-id',fileName:'复习资料.pdf',mimeType:'application/pdf'}],
          getFileDownloadUrl:async()=>({downloadUrl:'https://files.oaiusercontent.com/example?fake-one-time'}),
          uploadFile:async()=>({fileId:'fake-local'})
        }""")

        def display(out):
            page.goto("https://widget.invalid/")
            page.evaluate(
                "o=>{window.openai.toolOutput=o; window.dispatchEvent(new Event('openai:set_globals'))}",
                out,
            )

        form = c.ok("open_study_uploader", subject="HM", study_date="2026-12-10")
        display(form)
        page.click("#library")
        page.wait_for_selector("li")
        assert not calls
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.uncheck("#auto")
        page.click("#submit")
        page.get_by_text("已接收 1 份", exact=False).wait_for()
        assert calls == ["upload_study_files"]
        assert "fake-one-time" not in page.content()
        with tx(False) as db:
            assert not rows(db, "select * from jobs")
            assert (
                rows(db, "select id from files")[0]["id"]
                == hashlib.sha256(data).hexdigest()
            )
        display(form)
        page.set_input_files(
            "#picker", dict(name="设备.pdf", mimeType="application/pdf", buffer=data)
        )
        page.click("#submit")
        page.get_by_text("重复 1 份", exact=False).wait_for()
        jid = c.ok("generate_study_report", period="daily", end_date=today())["job_id"]
        once(Replay({"text": "离线样例"}))
        a = c.ok("get_artifact", artifact_id="report-" + jid)
        display(a)
        page.click("#prepare")
        page.wait_for_selector("#save")
        with page.expect_download() as downloaded:
            page.click("#save")
        assert downloaded.value.path().read_bytes() == "离线样例".encode()
        assert calls[-1] == "read_artifact_chunk"
        display(a | {"sha256": "0" * 64})
        page.click("#prepare")
        page.get_by_text("校验失败", exact=False).wait_for()
        assert page.is_hidden("#save")
        # Simulated ChatGPT returns the complete MCP envelope including embedded bytes.
        pdf = next((Path(__file__).parent / "evidence/Special").glob("*/paper.pdf"))
        original = pdf.read_bytes()
        aid = "paper-" + pdf.parent.name
        meta = {
            "mcp_tool_result": {
                "content": [
                    {
                        "type": "resource",
                        "resource": {
                            "uri": "study://artifact/" + aid,
                            "mimeType": "application/pdf",
                            "blob": base64.b64encode(original).decode(),
                        },
                    }
                ]
            }
        }
        display(
            dict(
                artifact_id=aid,
                mime_type="application/pdf",
                size=len(original),
                sha256=hashlib.sha256(original).hexdigest(),
            )
        )
        page.evaluate("m=>window.openai.toolResponseMetadata=m", meta)
        n = len(calls)
        page.click("#prepare")
        page.wait_for_selector("#save")
        with page.expect_download() as downloaded:
            page.click("#save")
        assert downloaded.value.path().read_bytes() == original and len(calls) == n
        page.goto("https://widget.invalid/")
        page.evaluate(
            """()=>{delete window.openai.selectFiles;delete window.openai.uploadFile;window.openai.toolOutput={mode:"study"};window.dispatchEvent(new Event("openai:set_globals"))}"""
        )
        assert (
            page.is_hidden("#submit")
            and "未提供文件接口" in page.locator("#message").inner_text()
        )
        assert not errors, errors
        browser.close()
    assert b"fake-one-time" not in path("Database/study.sqlite3").read_bytes()


def test_local_checks(client, monkeypatch):
    from StudyMCP.preflight import probe
    from Backend.app import app
    from fastapi.testclient import TestClient

    c = client
    del c.http.headers["Authorization"]
    assert "38" in probe(c.http, c.policy)
    assert "不一致" in probe(
        c.http, c.policy.model_copy(update={"resource": "https://other.invalid/mcp"})
    )
    assert not c.http.post("/api/bridge/preflight").is_success
    monkeypatch.setattr("StudyMCP.preflight.probe", lambda http, policy: "测试服务")
    with TestClient(app) as local:
        assert local.post("/api/bridge/preflight").status_code == 403
        result = local.post(
            "/api/bridge/preflight", headers={"X-Study": "local"}
        ).json()
        assert "未配置" in result["OAuth"] and result["MCP 服务"] == "测试服务"
