import hashlib
import http.client
import io
import ipaddress
import re
import socket
import ssl
import time
from urllib.parse import urlsplit

import pymupdf
from PIL import Image

from Backend.store import archive, check, enqueue, one, rows, tx

MAX = 150 * 1024**2
MIME = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "txt": "text/plain",
    "md": "text/markdown",
    "heic": "image/heic",
}


def download(url, hosts, *, limit=MAX):
    p = urlsplit(url)
    check(
        p.scheme == "https"
        and p.hostname in hosts
        and p.netloc in (p.hostname, p.hostname + ":443")
        and not p.fragment
        and not re.search(r"[\s\\\x00-\x1f]", url),
        "UNSAFE_URL",
    )
    addresses = [
        ipaddress.ip_address(r[4][0])
        for r in socket.getaddrinfo(p.hostname, 443, type=socket.SOCK_STREAM)
    ]
    check(
        addresses
        and all(
            ip.is_global
            and not ip.is_multicast
            and not getattr(ip, "ipv4_mapped", None)
            and not getattr(ip, "sixtofour", None)
            and not getattr(ip, "teredo", None)
            and not (ip.version == 6 and ip in ipaddress.ip_network("64:ff9b::/96"))
            for ip in addresses
        ),
        "UNSAFE_URL",
    )
    # Pin the validated address while retaining the original SNI and certificate checks.
    deadline = time.monotonic() + 45
    tls = ssl.create_default_context()
    conn = http.client.HTTPSConnection(p.hostname, 443, timeout=10, context=tls)
    try:
        with socket.create_connection((str(addresses[0]), 443), timeout=10) as sock:
            check(
                ipaddress.ip_address(sock.getpeername()[0]) == addresses[0],
                "UNSAFE_URL",
            )
            conn.sock = tls.wrap_socket(sock, server_hostname=p.hostname)
            conn.request(
                "GET",
                p.path + ("?" + p.query if p.query else ""),
                headers={"Accept-Encoding": "identity"},
            )
            with conn.getresponse() as res:
                check(res.status not in (401, 403, 404, 410), "LINK_EXPIRED")
                check(
                    res.status == 200
                    and res.getheader("Content-Encoding", "identity") == "identity",
                    "DOWNLOAD_DENIED",
                )
                length = res.getheader("Content-Length")
                check(not length or 0 < int(length) <= limit, "INVALID_SIZE")
                buf = bytearray()
                while True:
                    check(time.monotonic() < deadline, "DOWNLOAD_TIMEOUT")
                    block = res.read1(65536)
                    if not block:
                        break
                    buf.extend(block)
                    check(len(buf) <= limit, "INVALID_SIZE")
                check(buf and (not length or len(buf) == int(length)), "INCOMPLETE")
                return bytes(buf)
    finally:
        conn.close()


def inspect(data, name, mime):
    check(0 < len(data) <= MAX, "INVALID_SIZE")
    check(not re.search(r'[\\/:*?"<>|\x00-\x1f]|\.\.', name), "INVALID_NAME")
    render = None
    suffix = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if suffix == "jpeg":
        suffix = "jpg"
    if data.startswith(b"%PDF-"):
        check(b"%%EOF" in data[-4096:], "INCOMPLETE")
        ext = "pdf"
    elif suffix in ("txt", "md") or (
        not suffix and mime in ("text/plain", "text/markdown")
    ):
        ext = suffix or ("md" if mime == "text/markdown" else "txt")
        check(
            len(data) <= 2_000_000 and "\x00" not in data.decode("utf-8-sig"),
            "INVALID_TEXT",
        )
        with pymupdf.open(stream=data, filetype="txt") as doc:
            check(0 < len(doc) <= 800, "INVALID_SIZE")
            render = doc.convert_to_pdf()
    else:
        with Image.open(io.BytesIO(data)) as pic:
            ext = {"PNG": "png", "JPEG": "jpg", "HEIF": "heic", "HEIC": "heic"}.get(
                pic.format
            )
            check(
                ext
                and pic.width * pic.height <= 40_000_000
                and getattr(pic, "n_frames", 1) == 1,
                "INVALID_IMAGE",
            )
            pic.load()
            if ext == "heic":
                out = io.BytesIO()
                pic.convert("RGB").save(out, format="PNG")
                render = out.getvalue()
    check(not suffix or suffix == ext, "TYPE_MISMATCH")
    check(
        not mime
        or mime.split(";")[0] in (MIME[ext], "application/octet-stream")
        or (ext == "md" and mime == "text/plain"),
        "TYPE_MISMATCH",
    )
    return name if suffix else (name or "upload") + "." + ext, render


def upload(a, hosts):
    result = {
        "source_ids": [],
        "accepted_files": [],
        "duplicate_files": [],
        "rejected_files": [],
        "job_ids": [],
        "job_id": None,
    }
    exam = a.get("exam_id")
    auto = a.get("auto_grade", a.get("auto_import", True))
    for i, f in enumerate(a["files"]):
        try:
            if exam:
                with tx(False) as c:
                    one(c, "select id from exams where id=?", exam)
            data = download(f["download_url"], hosts)
            name, render = inspect(data, f.get("file_name", ""), f.get("mime_type", ""))
            digest = hashlib.sha256(data).hexdigest()
            with tx() as c:
                if exam:
                    one(c, "select id from exams where id=?", exam)
                old = rows(
                    c,
                    "select f.id,r.exam_id from files f left join receipts r on r.source_id=f.id where f.id=?",
                    digest,
                )
                if old:
                    check(
                        old[0]["exam_id"] == exam
                        and (
                            exam
                            or not c.execute(
                                "select 1 from exams where answer=?", (digest,)
                            ).fetchone()
                        ),
                        "SOURCE_CONFLICT",
                    )
                    key = "duplicate_files"
                    jobs = rows(
                        c,
                        "select id from jobs where json_extract(query,'$.file')=? order by rowid desc limit 1",
                        digest,
                    )
                    jid = jobs[0]["id"] if jobs else None
                else:
                    r = archive(
                        c,
                        name,
                        data,
                        exam,
                        a.get("study_date"),
                        inbox=True,
                        auto=auto,
                        subject=a.get("subject"),
                        document_type=a.get(
                            "document_type", "答卷" if exam else "学习资料"
                        ),
                        render=render,
                    )
                    jid = r.get("job")
                    key = "accepted_files"
            result[key].append(
                {"index": i, "source_id": digest, "name": name, "job_id": jid}
            )
            result["source_ids"].append(digest)
            if jid:
                result["job_ids"].append(jid)
        except Exception as exc:
            code = (
                str(exc)
                if isinstance(exc, ValueError)
                and re.fullmatch("[A-Z_]{3,32}", str(exc))
                else "INVALID_FILE_OR_BINDING"
            )
            if isinstance(exc, (OSError, http.client.HTTPException)):
                code = "TRANSFER_FAILED"
            result["rejected_files"].append({"index": i, "code": code})
    if result["job_ids"]:
        result["job_id"] = result["job_ids"][0]
    result["status"] = (
        "received"
        if not result["rejected_files"]
        else ("partial" if result["source_ids"] else "rejected")
    )
    return result


def queue_source(c, a):
    fid = a["source_id"]
    eid = a.get("exam_id")
    f = one(
        c,
        "select f.path,r.* from files f left join receipts r on f.id=r.source_id where f.id=?",
        fid,
    )
    check(f["exam_id"] == eid, "绑定错误")
    if eid:
        one(c, "select id from exams where id=? and answer=?", eid, fid)
    else:
        check(
            not c.execute("select 1 from exams where answer=?", (fid,)).fetchone(),
            "答卷",
        )
    prev = rows(
        c,
        "select id from jobs where json_extract(query,'$.file')=? and json_extract(query,'$.exam') is ? order by rowid desc limit 1",
        fid,
        eid,
    )
    if prev:
        return prev[0]["id"]
    jid = enqueue(
        c,
        "grade_exam" if eid else "import_pdf",
        [f["path"], f["path"].rsplit("/", 1)[0] + "/index.json"],
        {
            "file": fid,
            "exam": eid,
            "day": a.get("study_date") or f["study_date"],
            "subject": f["subject"],
            "document_type": f["document_type"],
        },
    )
    c.execute("update dispatch set origin='ChatGPT' where job_id=?", (jid,))
    return jid
