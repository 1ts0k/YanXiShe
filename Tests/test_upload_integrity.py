"""Exercise upload and recovery failures using synthetic files and isolated databases."""

import sqlite3
from contextlib import closing
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from Backend import app as api
from Backend import store
from Backend.app import app
from Backend.incremental import register_upload
from Tests.test_daily_review import make_question


def pdf(label):
    buf = BytesIO()
    canvas = Canvas(buf, invariant=1)
    canvas.drawString(40, 800, label)
    canvas.save()
    return buf.getvalue()


@pytest.fixture
def client(home):
    with TestClient(app, headers={"x-study": "local"}) as session:
        yield session


def upload(client, key, payload, name="work.pdf", **options):
    return client.post(
        "/api/study-uploads",
        data={"idempotency_key": key, **options},
        files={"files": (name, payload, "application/pdf")},
    )


def test_fingerprint_covers_data_and_all_bindings(client):
    with store.tx() as c:
        first = make_question(c, "幂等甲")
        second = make_question(c, "幂等乙")
    data = dict(submission_type="question", question_id=first, study_date=store.today())
    payload = pdf("first")
    result = upload(client, "same", payload, **data)
    result.raise_for_status()
    for changed in (
        {"payload": pdf("second")},
        {"name": "other.pdf"},
        {"study_date": (date.today() - timedelta(days=1)).isoformat()},
        {"submission_type": "study_material"},
        {"question_id": second},
        {"processing_mode": "queue"},
        {"upload_mode": "batch"},
    ):
        response = upload(client, "same", **({"payload": payload, **data} | changed))
        assert response.status_code == 400 and "幂等键" in response.text
    replay = upload(client, "same", payload, **data).json()
    assert replay["session_id"] == result.json()["session_id"]
    with store.tx(False) as c:
        assert c.execute("select count(*) from upload_items").fetchone()[0] == 1
        assert not c.execute("select * from study_attempts").fetchall()


def test_single_and_batch_limits(client, monkeypatch):
    a, b = pdf("first"), pdf("second")
    assert api.MAX_BATCH_BYTES == 150 * 1024**2
    monkeypatch.setattr(api, "MAX_BATCH_BYTES", len(a) + len(b))

    def submit(mode, key, payloads):
        return client.post(
            "/api/study-uploads",
            data={"upload_mode": mode, "idempotency_key": key},
            files=[("files", (f"{i}.pdf", p)) for i, p in enumerate(payloads)],
        )

    assert submit("single", "empty", []).status_code == 422
    assert submit("single", "two", [a, b]).status_code == 400
    assert submit("batch", "over", [a, b + b" "]).status_code == 400
    assert len(submit("batch", "exact", [a, b]).json()["items"]) == 2
    with store.tx(False) as c:
        assert c.execute("select count(*) from upload_sessions").fetchone()[0] == 1


def test_failed_batch_preserves_existing_files_and_removes_new_ones(client, home):
    old = pdf("old")
    upload(client, "old", old).raise_for_status()
    folder = next((home / "Sources").iterdir())
    preview, index = folder / "1.png", folder / "index.json"
    preview.write_bytes(b"existing preview")
    index.write_bytes(index.read_bytes() + b"\n")
    saved = {f: f.read_bytes() for f in folder.iterdir()}
    response = client.post(
        "/api/study-uploads",
        data={
            "upload_mode": "batch",
            "idempotency_key": "mixed",
            "processing_mode": "queue",
        },
        files=[("files", ("file.pdf", p)) for p in (old, pdf("new"), b"invalid")],
    )
    assert response.status_code == 400
    assert list((home / "Sources").iterdir()) == [folder]
    assert {f: f.read_bytes() for f in folder.iterdir()} == saved
    assert not list((home / "Jobs").glob("J-*"))
    with store.tx(False) as c:
        assert c.execute("select count(*) from files").fetchone()[0] == 1
        assert not c.execute("select * from jobs").fetchall()
    index.write_bytes(b"broken")
    assert upload(client, "damaged", old).status_code == 400
    assert index.read_bytes() == b"broken" and preview.read_bytes() == saved[preview]


def test_archive_rolls_back_on_io_and_commit_failure(home, monkeypatch):
    payload = pdf("rollback")
    write = store._write_new

    def fail_index(c, target, content):
        write(c, target, content)
        if target.name == "index.json":
            raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(store, "_write_new", fail_index)
        with pytest.raises(OSError, match="disk full"), store.tx() as c:
            store.archive(c, "example.pdf", payload)
    assert not list((home / "Sources").iterdir())
    with pytest.raises(sqlite3.IntegrityError), store.tx() as c:
        store.archive(c, "example.pdf", payload)
        c.execute("pragma defer_foreign_keys=on")
        c.execute("insert into logs(file) values('missing')")
    assert not list((home / "Sources").iterdir())
    with store.tx(False) as c:
        assert not c.execute("select * from files").fetchall()
        assert not c.execute("select * from jobs").fetchall()


def test_post_commit_mirror_failure_keeps_archive(home, monkeypatch):
    payload = pdf("committed")
    replace = Path.replace

    def fail_mirror(self, target):
        if target.parent == home / "Jobs":
            raise OSError("mirror failed")
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", fail_mirror)
    with pytest.raises(OSError, match="mirror failed"), store.tx() as c:
        store.archive(c, "example.pdf", payload)
    with store.tx(False) as c:
        assert (
            home / store.one(c, "select path from files")["path"]
        ).read_bytes() == payload
        assert c.execute("select count(*) from jobs").fetchone()[0] == 1
    assert not list((home / "Jobs").glob("*.tmp"))


def test_attempt_reuse_and_explicit_rebinding(client):
    with store.tx() as c:
        qid = make_question(c, "关联甲")
        other = make_question(c, "关联乙")
    opts = dict(submission_type="attempt", question_id=qid, processing_mode="queue")
    a, b = pdf("a"), pdf("b")
    first = upload(client, "a", a, **opts).json()
    item = first["items"][0]["upload_item"]
    second = upload(client, "b", b, **opts).json()["items"][0]["upload_item"]
    other_id = second["attempt_id"]
    with store.tx() as c:
        session = store.one(
            c, "select * from upload_sessions where id=?", first["session_id"]
        )
        source = {"file": item["source_id"]}
        assert register_upload(c, session, source, opts) == (item, True)
        for change in ({"question_id": other}, {"attempt_id": other_id}):
            with pytest.raises(ValueError, match="改绑"):
                register_upload(c, session, source, opts | change)
    repeated = upload(client, "repeat", a, **opts).json()["items"][0]
    assert (
        repeated["file_reused"]
        and repeated["upload_item"]["attempt_id"] == item["attempt_id"]
    )
    assert upload(client, "conflict", a, attempt_id=other_id, **opts).status_code == 400
    upload(
        client, "other-question", a, **(opts | {"question_id": other})
    ).raise_for_status()
    for kind in ("correction", "answer"):
        extra = {"attempt_id": other_id} if kind == "correction" else {}
        for mode in ("queue", "immediate"):
            result = upload(
                client,
                kind + mode,
                a,
                submission_type=kind,
                processing_mode=mode,
                question_id=qid,
                **extra,
            )
            result.raise_for_status()
            assert result.json()["items"][0]["job_id"] is None
    with store.tx(False) as c:
        for table, count in (
            ("study_attempts", 3),
            ("attempt_revisions", 3),
            ("correction_records", 1),
            ("jobs", 0),
            ("attempts", 0),
            ("changes", 0),
        ):
            assert c.execute(f"select count(*) from {table}").fetchone()[0] == count


def test_retest_flags_and_existing_attempt(client):
    with store.tx() as c:
        qid = make_question(c, "复测")
    opts = dict(
        submission_type="attempt",
        question_id=qid,
        processing_mode="immediate",
        activity_type="independent_retest",
        independence="independent",
        hint_used="0",
        answer_viewed="0",
    )
    item = upload(client, "ok", pdf("ok"), **opts).json()["items"][0]["upload_item"]
    for key in ("hint_used", "answer_viewed"):
        for value in ("1", ""):
            response = upload(client, key + value, pdf("bad"), **(opts | {key: value}))
            assert response.status_code == 400
    response = upload(
        client,
        "wrong-type",
        pdf("other"),
        submission_type="attempt",
        question_id=qid,
        attempt_id=item["attempt_id"],
        independence="hinted",
        hint_used="1",
    )
    assert response.status_code == 400
    with store.tx(False) as c:
        assert c.execute("select count(*) from attempt_revisions").fetchone()[0] == 1
        assert not c.execute("select * from jobs").fetchall()


@pytest.mark.parametrize("version", [4, 5, 6])
def test_restore_checks_each_required_table_before_replacement(home, version):
    before = store.dbpath().read_bytes()
    name = f"schema-{version}.sqlite3"
    backup = home / "Backups" / name
    with closing(sqlite3.connect(backup)) as c:
        for number in range(1, version + 1):
            script = "schema.sql" if number == 1 else f"v{number}.sql"
            c.executescript(
                (store.BASE / "Backend" / script).read_text(encoding="utf8")
            )
        schema = list(c.iterdump())
        tables = [
            r[0] for r in c.execute("select name from sqlite_master where type='table'")
        ]
    for table in tables:
        broken = home / "Backups" / f"no-{table}.sqlite3"
        with closing(sqlite3.connect(broken)) as c:
            c.executescript("\n".join(schema))
            c.execute(f"pragma user_version={version}")
            c.execute(f"drop table {table}")
        with pytest.raises(ValueError, match="数据库结构不匹配"):
            store.restore(broken.name)
        assert store.dbpath().read_bytes() == before
    if version == 6:
        with closing(sqlite3.connect(backup)) as c:
            c.execute("alter table upload_sessions drop column request_fingerprint")
        with pytest.raises(ValueError, match="数据库结构不匹配"):
            store.restore(name)
        assert store.dbpath().read_bytes() == before
    else:
        store.restore(name)
        with store.tx(False) as c:
            assert c.execute("pragma user_version").fetchone()[0] == 6
