import pytest

from Backend.store import (
    DONE,
    REVIEW,
    RUN,
    WAIT,
    archive,
    backup,
    job,
    one,
    path,
    restore,
    transition,
    tx,
)


def test_store(home):
    import pymupdf as p

    doc = p.open()
    doc.new_page().insert_text((40, 40), "Example")
    data = doc.tobytes()
    with tx() as c:
        a = archive(c, "demo.pdf", data)
        assert archive(c, "copy.pdf", data)["duplicate"]
        assert job(c, a["job"])["status"] == WAIT
    b = backup()
    assert path("Jobs/" + a["job"] + ".json").exists()
    with tx() as c:
        transition(c, a["job"], RUN)
        transition(c, a["job"], REVIEW, {"issue": "? "})
        transition(c, a["job"], RUN)
        transition(c, a["job"], DONE)
        with pytest.raises(ValueError):
            transition(c, a["job"], RUN)
    restore(b)
    with tx(False) as c:
        assert job(c, a["job"])["status"] == WAIT
        assert path(one(c, "select path from files")["path"]).read_bytes() == data
