"""Interactive first-time setup. Only read public metadata on the issuer origin."""

import json
from urllib.parse import urlsplit

from Backend.store import check, path
from StudyMCP.auth import Policy, https_origin
from StudyMCP.files import download
from StudyMCP.preflight import URL

READ = ["study:read", "jobs:read"]
CORE = READ + [
    "sources:read",
    "sources:upload",
    "questions:read",
    "exams:create",
    "exams:read",
    "artifacts:read",
]


def public_keys(issuer, scopes):
    origin = https_origin(issuer)
    hosts = [urlsplit(origin).hostname]

    def get(url):
        check(https_origin(url) == origin, "发现地址必须同源")
        return json.loads(download(url, hosts, limit=512 * 1024))

    suffix = urlsplit(issuer).path.rstrip("/")
    meta = get(origin + "/.well-known/oauth-authorization-server" + suffix)
    check(meta["issuer"] == issuer, "签发者不符")
    for field in ("authorization_endpoint", "token_endpoint", "registration_endpoint"):
        if field != "registration_endpoint" or field in meta:
            check(https_origin(meta[field]) == origin, "授权端点必须同源")
    check(
        "S256" in meta["code_challenge_methods_supported"]
        and "code" in meta["response_types_supported"],
        "需要授权码和 PKCE S256",
    )
    if "scopes_supported" in meta:
        check(set(scopes) <= set(meta["scopes_supported"]), "授权服务器未声明所需范围")
    keys = []
    for item in get(meta["jwks_uri"])["keys"]:
        check(
            not ({"d", "p", "q", "dp", "dq", "qi", "oth", "k"} & item.keys()),
            "拒绝非公开密钥",
        )
        if (
            item.get("kty") == "RSA"
            and item.get("use", "sig") == "sig"
            and item.get("alg", "RS256") == "RS256"
            and "verify" in item.get("key_ops", ["verify"])
        ):
            keys.append({f: item[f] for f in ("kty", "kid", "n", "e")})
    check(keys, "没有可用的 RS256 公钥")
    return {"keys": keys}


def create(issuer, audience, subject, scopes):
    target = path("Config/mcp.json")
    check(not target.exists(), "配置已存在")
    https_origin(audience)
    policy = Policy(
        issuer=issuer,
        resource=URL + "/mcp",
        audience=audience,
        subject=subject,
        scopes=scopes,
        jwks=public_keys(issuer, scopes),
    )
    payload = policy.model_dump_json(indent=2)
    target.parent.mkdir(exist_ok=True)
    with target.open("x", encoding="utf8") as f:
        f.write(payload)


def main():
    if path("Config/mcp.json").exists():
        raise SystemExit("配置已存在，未覆盖。")
    print("仅适用于已开通的同源 OAuth 服务。只输入公开标识，不要输入密钥或令牌。")
    issuer = input("自有授权服务的 HTTPS issuer（将联网读取发现文档和公钥）> ").strip()
    audience = input("已核实的 HTTPS 资源受众 audience > ").strip()
    subject = input("本人固定账号标识 sub > ").strip()
    print("默认只读", ", ".join(READ))
    print("输入 P0 可配置上传、查题、出卷、取卷上限", ", ".join(CORE))
    scopes = CORE if input("权限上限 [回车只读 / P0] > ").strip() == "P0" else READ
    try:
        create(issuer, audience, subject, scopes)
    except Exception:  # noqa: BLE001 - do not render untrusted provider data
        raise SystemExit(
            "配置未完成，检查同源发现文档、S256、权限范围、RS256 公钥与目录。"
        ) from None
    print("已保存公开配置。尚未授权或连接。")


if __name__ == "__main__":
    main()
