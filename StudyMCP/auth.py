import json
import re
import time
from urllib.parse import urlsplit

import jwt
from pydantic import BaseModel, ConfigDict, Field, model_validator

from Backend.store import check, dump, now, one, path, tx
from StudyMCP.schemas import SCOPES


def https_origin(url):
    p = urlsplit(url)
    check(
        p.scheme == "https"
        and p.hostname
        and p.netloc in (p.hostname, p.hostname + ":443")
        and not re.search(r'[\s\\\x00-\x1f?#"]', url)
        and url.startswith("https://"),
        "HTTPS 配置无效",
    )
    return "https://" + p.netloc


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issuer: str
    resource: str
    audience: str | None = None
    subject: str = Field(min_length=1, max_length=200)
    jwks: dict
    download_hosts: list[str] = ["files.oaiusercontent.com"]
    scopes: list[str] = ["study:read", "jobs:read"]
    public_download: bool = False

    @model_validator(mode="after")
    def valid(self):
        https_origin(self.issuer)
        if self.resource == "http://127.0.0.1:8767/mcp":
            check(
                self.audience and not self.public_download, "请核对隧道受众及下载设置"
            )
            https_origin(self.audience)
        else:
            https_origin(self.resource)
        check(
            urlsplit(self.resource).path == "/mcp" and set(self.scopes) <= set(SCOPES),
            "资源或范围错误",
        )
        check(
            self.jwks["keys"]
            and all(
                k["kty"] == "RSA"
                and "d" not in k
                and k.get("use", "sig") == "sig"
                and k.get("alg", "RS256") == "RS256"
                and isinstance(k["kid"], str)
                and k["kid"]
                for k in self.jwks["keys"]
            ),
            "只允许公开签名密钥",
        )
        check(
            len({k["kid"] for k in self.jwks["keys"]}) == len(self.jwks["keys"]),
            "重复公钥标识",
        )
        for k in self.jwks["keys"]:
            check(
                not ({"p", "q", "dp", "dq", "qi", "oth"} & k.keys())
                and jwt.algorithms.RSAAlgorithm.from_jwk(k).key_size >= 2048,
                "RSA 公钥无效",
            )
        return self

    @property
    def metadata(self):
        return self.resource[:-4] + "/.well-known/oauth-protected-resource/mcp"

    def verify(self, header, required):
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token or len(token) > 10000:
            raise PermissionError("invalid_token")
        try:
            kid = jwt.get_unverified_header(token)["kid"]
            key = next(k for k in self.jwks["keys"] if k["kid"] == kid)
            pub = jwt.algorithms.RSAAlgorithm.from_jwk(key)
            if pub.key_size < 2048:
                raise ValueError()
            claims = jwt.decode(
                token,
                pub,
                algorithms=["RS256"],
                issuer=self.issuer,
                audience=self.audience or self.resource,
                options={
                    "require": ["exp", "iat", "iss", "aud", "sub", "scope"],
                    "strict_aud": True,
                },
            )
            if claims["sub"] != self.subject or not isinstance(claims["scope"], str):
                raise ValueError()
        except Exception:
            raise PermissionError("invalid_token") from None
        with tx(False) as c:
            g = one(c, "select * from grants where id=1")
        if int(claims["iat"]) <= g["revoked_before"]:
            raise PermissionError("invalid_token")
        allowed = set(self.scopes) & set(claims["scope"].split())
        if g["scopes"] is not None:
            allowed &= set(json.loads(g["scopes"]))
        if not set(required) <= allowed:
            raise PermissionError("insufficient_scope")
        return sorted(allowed)


def load():
    f = path("Config/mcp.json")
    return Policy.model_validate_json(f.read_bytes()) if f.exists() else None


def audit_call(tool, outcome, summary="", jid=None, principal=None):
    with tx() as c:
        c.execute(
            "insert into bridge_audit(created,principal,tool,summary,outcome,job_id) values(?,?,?,?,?,?)",
            (now(), principal, tool, summary, outcome, jid),
        )


def set_grants(c, scopes=None):
    if scopes is not None:
        check(
            isinstance(scopes, list) and set(scopes) <= set(load().scopes),
            "超出本机策略",
        )
    c.execute(
        "update grants set revoked_before=?,scopes=? where id=1",
        (int(time.time()), dump(scopes or [])),
    )
    c.execute(
        "insert into bridge_audit(created,principal,tool,summary,outcome) values(?,?,?,?,?)",
        (now(), "本机", "permissions", dump(scopes or []), "updated"),
    )
