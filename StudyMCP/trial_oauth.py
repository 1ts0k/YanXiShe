"""Short-lived OAuth for isolated smoke tests. No remote approval endpoint."""

import base64
import hashlib
import json
import re
import secrets
import time
from collections import deque
from html import escape
from urllib.parse import parse_qsl, urlencode

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from Backend.store import check
from StudyMCP.auth import Policy, https_origin
from StudyMCP.preflight import URL

LABELS = {
    "study:read": "读取学习记录",
    "jobs:read": "查看任务",
    "questions:read": "查询题库",
    "sources:read": "查询资料",
    "exams:read": "查看试卷",
    "artifacts:read": "下载产物",
    "sources:upload": "上传资料和申请解析",
    "exams:create": "申请出卷与验题",
}
COOKIE = "__Host-study-trial"


def digest(value):
    return hashlib.sha256(value.encode("ascii")).digest()


def fields(data):
    pairs = parse_qsl(
        data, keep_blank_values=True, strict_parsing=True, max_num_fields=24
    )
    check(len(dict(pairs)) == len(pairs), "duplicate")
    return dict(pairs)


def page(body, status=200):
    return HTMLResponse(
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>研习室 · 隔离验收</title>"
        "<style>body{font:17px/1.65 system-ui;color:#1b362e;background:#f4f6f2;"
        "max-width:32em;margin:8vh auto;padding:24px}strong{font:700 30px monospace;"
        "letter-spacing:3px}button{background:#195342;color:white;font:inherit;"
        "padding:10px 20px;border:0;border-radius:8px;cursor:pointer}</style>"
        "<main><h1>研习室 · 隔离验收</h1>" + body + "</main></html>",
        status_code=status,
    )


class Trial:
    def __init__(self, issuer, audience, callback):
        check(https_origin(issuer) == issuer, "授权地址必须是 HTTPS 源")
        check(
            re.fullmatch(
                r"https://chatgpt\.com/connector/oauth/[a-zA-Z0-9_-]{8,128}", callback
            ),
            "仅允许当前 ChatGPT 插件的精确回调",
        )
        self.callback = callback
        self.client = "study-" + secrets.token_hex(10)
        self.key = generate_private_key(public_exponent=65537, key_size=2048)
        public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
        self.kid = secrets.token_hex(12)
        self.policy = Policy(
            issuer=issuer,
            resource=URL + "/mcp",
            audience=audience,
            subject="trial-" + secrets.token_hex(12),
            scopes=list(LABELS),
            jwks={"keys": [dict(public, kid=self.kid, alg="RS256", use="sig")]},
        )
        self.pending = {}
        self.codes = {}
        self.events = deque()

    def prune(self):
        now = time.monotonic()
        for pool in (self.pending, self.codes):
            for key in list(pool):
                if pool[key]["end"] <= now:
                    del pool[key]

    def lookup(self, number):
        self.prune()
        entry = self.pending.get(number)
        check(entry and not entry["approved"], "配对码不存在或已失效")
        return entry["scopes"]

    def approve(self, number, scopes):
        # Only called from a local interactive process. No route can invoke this.
        check(scopes and tuple(scopes) == self.lookup(number), "请逐项确认本次权限")
        self.pending[number]["approved"] = True

    async def metadata(self, request):
        base = self.policy.issuer
        return JSONResponse(
            {
                "issuer": base,
                "authorization_endpoint": base + "/authorize",
                "token_endpoint": base + "/token",
                "jwks_uri": base + "/jwks",
                "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code"],
                "code_challenge_methods_supported": ["S256"],
                "scopes_supported": list(LABELS),
                "token_endpoint_auth_methods_supported": ["none"],
                "authorization_response_iss_parameter_supported": True,
            }
        )

    async def jwks(self, request):
        return JSONResponse(self.policy.jwks)

    async def start(self, request):
        p = fields(request.scope["query_string"].decode("ascii"))
        check(
            len(self.pending) < 32
            and p["response_type"] == "code"
            and p["client_id"] == self.client
            and p["redirect_uri"] == self.callback
            and p["resource"] == self.policy.audience
            and 0 < len(p["state"]) <= 2048
            and p["code_challenge_method"] == "S256"
            and re.fullmatch(r"[A-Za-z0-9_-]{43}", p["code_challenge"]),
            "invalid_request",
        )
        scopes = tuple(sorted(set(p.get("scope", "study:read jobs:read").split())))
        check(scopes and set(scopes) <= LABELS.keys(), "invalid_scope")
        number = secrets.token_hex(5).upper()
        browser = secrets.token_urlsafe(32)
        self.pending[number] = {
            "end": time.monotonic() + 300,
            "browser": digest(browser),
            "approved": False,
            "scopes": scopes,
            "state": p["state"],
            "challenge": p["code_challenge"],
        }
        items = "".join("<li>" + escape(LABELS[s]) + "</li>" for s in scopes)
        res = page(
            "<p>ChatGPT 请求以下权限，仅限临时测试库。</p><ul>"
            + items
            + "</ul><p>在这台电脑的研习室联调窗口输入下方配对码，核对权限后再返回。</p>"
            f"<strong>{number}</strong><p>5 分钟内有效。请勿将配对码发送给他人。</p>"
            '<form method="post" action="/continue"><input type="hidden" name="request" value="'
            + number
            + '"><button>已在本机授权，返回 ChatGPT</button></form>'
        )
        res.set_cookie(
            COOKIE, browser, secure=True, httponly=True, samesite="lax", max_age=300
        )
        return res

    async def finish(self, request):
        check(request.headers.get("origin") == self.policy.issuer, "invalid_origin")
        number = request.state.form["request"]
        entry = self.pending[number]
        check(
            secrets.compare_digest(entry["browser"], digest(request.cookies[COOKIE])),
            "invalid_browser",
        )
        if not entry["approved"]:
            return page(
                "<p>尚未在本机授权。请返回上一页核对配对码，或关闭窗口取消。</p>", 403
            )
        del self.pending[number]
        code = secrets.token_urlsafe(32)
        self.codes[digest(code)] = {
            "end": time.monotonic() + 60,
            "scopes": entry["scopes"],
            "challenge": entry["challenge"],
        }
        params = urlencode(
            {"code": code, "state": entry["state"], "iss": self.policy.issuer}
        )
        res = RedirectResponse(self.callback + "?" + params, status_code=303)
        res.delete_cookie(COOKIE, secure=True, httponly=True)
        return res

    async def token(self, request):
        p = request.state.form
        check(
            p["grant_type"] == "authorization_code"
            and p["client_id"] == self.client
            and p["redirect_uri"] == self.callback
            and p["resource"] == self.policy.audience
            and not request.headers.get("authorization")
            and "client_secret" not in p,
            "invalid_grant",
        )
        entry = self.codes.pop(digest(p["code"]))
        verifier = p["code_verifier"]
        check(re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier), "invalid_grant")
        challenge = base64.urlsafe_b64encode(digest(verifier)).decode().rstrip("=")
        check(secrets.compare_digest(entry["challenge"], challenge), "invalid_grant")
        now = int(time.time())
        scope = " ".join(entry["scopes"])
        token = jwt.encode(
            {
                "iss": self.policy.issuer,
                "sub": self.policy.subject,
                "aud": self.policy.audience,
                "iat": now,
                "exp": now + 900,
                "scope": scope,
                "client_id": self.client,
                "jti": secrets.token_hex(16),
            },
            self.key,
            algorithm="RS256",
            headers={"kid": self.kid, "typ": "at+jwt"},
        )
        return JSONResponse(
            {
                "access_token": token,
                "token_type": "Bearer",
                "expires_in": 900,
                "scope": scope,
            }
        )

    def app(self):
        app = Starlette(
            routes=[
                Route("/.well-known/oauth-authorization-server", self.metadata),
                Route("/jwks", self.jwks),
                Route("/authorize", self.start),
                Route("/continue", self.finish, methods=["POST"]),
                Route("/token", self.token, methods=["POST"]),
            ]
        )
        app.router.redirect_slashes = False

        async def guard(request: Request, call_next):
            now = time.monotonic()
            self.prune()
            while self.events and self.events[0] < now - 60:
                self.events.popleft()
            if len(self.events) >= 90:
                return Response(status_code=429)
            self.events.append(now)
            try:
                check(request.headers.get("host") == self.policy.issuer[8:], "host")
                check(len(request.scope["query_string"]) <= 8192, "size")
                if request.method == "POST":
                    check(
                        request.headers.get("content-type", "").split(";")[0]
                        == "application/x-www-form-urlencoded",
                        "type",
                    )
                    data = bytearray()
                    async for part in request.stream():
                        check(len(data) + len(part) <= 16384, "size")
                        data.extend(part)
                    request.state.form = fields(data.decode("ascii"))
                res = await call_next(request)
            except (KeyError, ValueError, TypeError):
                res = JSONResponse(
                    {
                        "error": "invalid_grant"
                        if request.url.path == "/token"
                        else "invalid_request"
                    },
                    400,
                )
            res.headers.update(
                {
                    "Cache-Control": "no-store",
                    "Pragma": "no-cache",
                    "Referrer-Policy": "no-referrer",
                    "X-Frame-Options": "DENY",
                    "X-Content-Type-Options": "nosniff",
                    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self' https://chatgpt.com",
                }
            )
            return res

        app.add_middleware(BaseHTTPMiddleware, dispatch=guard)
        return app
