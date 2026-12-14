"""One-session, password-protected browser fallback on loopback only."""

import getpass
import secrets
import uvicorn
from fastapi import FastAPI, Depends, Form, HTTPException, UploadFile, Request
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from starlette.middleware.trustedhost import TrustedHostMiddleware
from Backend.store import init, tx, archive, today, SUB, check
from StudyMCP.files import inspect, MAX
from StudyMCP.auth import audit_call


def create_app(password):
    def verify(creds: HTTPBasicCredentials = Depends(HTTPBasic())):
        if creds.username != "study" or not secrets.compare_digest(
            creds.password.encode(), password.encode()
        ):
            raise HTTPException(
                401, headers={"WWW-Authenticate": 'Basic realm="study"'}
            )

    app = FastAPI(
        dependencies=[Depends(verify)], docs_url=None, redoc_url=None, openapi_url=None
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])

    @app.get("/", response_class=HTMLResponse)
    def form():
        return HTMLResponse(
            """<!doctype html><meta charset=utf-8><title>本机资料归档</title>
        <h1>本机资料归档</h1><form method=post enctype=multipart/form-data>
        <p>本机手动任务，原件保留在本机。未确认学习日期可留空。</p>
        <p><input type=file name=file required></p><label>学习日期 <input name=day type=date></label>
        <select name=subject><option value="">科目待定</option>"""
            + "".join(f'<option value="{s}">{n}</option>' for s, n in SUB.items())
            + """</select><button>归档并创建手动任务</button></form>""",
            headers={
                "Content-Security-Policy": "default-src 'none'; form-action 'self'; frame-ancestors 'none'",
                "Cache-Control": "no-store",
            },
        )

    @app.post("/")
    def submit(
        req: Request, file: UploadFile, day: str = Form(""), subject: str = Form("")
    ):
        if req.headers.get("origin") != "http://127.0.0.1:8768":
            raise HTTPException(403)
        try:
            data = file.file.read(MAX + 1)
            name, render = inspect(data, file.filename or "", file.content_type)
            check(day <= today() and (not subject or subject in SUB), "参数错误")
            with tx() as c:
                r = archive(
                    c,
                    name,
                    data,
                    day=day or None,
                    subject=subject or None,
                    render=render,
                )
            audit_call("local_upload", "ok", jid=r.get("job"), principal="本机")
            return r
        except Exception:
            raise HTTPException(400, "请检查文件、日期与格式") from None

    return app


if __name__ == "__main__":
    init()
    password = getpass.getpass("设置本次会话口令（至少 16 个 ASCII 字符，不显示）：")
    if len(password) < 16 or not password.isascii():
        raise SystemExit("口令格式错误")
    print("打开 http://127.0.0.1:8768/ 用户名 study，结束后按 Ctrl+C。")
    uvicorn.run(
        create_app(password),
        host="127.0.0.1",
        port=8768,
        access_log=False,
        proxy_headers=False,
    )
