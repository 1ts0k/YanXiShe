import pytest

from Backend.store import init


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDY_HOME", str(tmp_path))
    init()
    return tmp_path
