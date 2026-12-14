from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SYNC_SCRIPT = PROJECT_ROOT / "Scripts" / "sync_github.py"
GIT = shutil.which("git")


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        [GIT or "git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode:
        raise AssertionError(f"git {args[0]} failed: {result.stderr}")
    return result.stdout.strip()


@pytest.fixture
def repository(tmp_path: Path) -> tuple[Path, Path, dict[str, str]]:
    origin = tmp_path / "origin.git"
    project = tmp_path / "project"
    state = tmp_path / "local-state"
    project.mkdir()
    git(tmp_path, "init", "--bare", "--initial-branch=main", str(origin))
    git(project, "init", "--initial-branch=main")
    git(project, "config", "user.name", "Sync Test")
    git(project, "config", "user.email", "sync-test@example.invalid")
    (project / "Scripts").mkdir()
    shutil.copyfile(SYNC_SCRIPT, project / "Scripts" / "sync_github.py")
    (project / ".gitignore").write_text("/Sources/\n", encoding="utf-8")
    (project / "README.md").write_text("base\n", encoding="utf-8")
    git(project, "add", "-A")
    git(project, "commit", "-m", "initial")
    git(project, "remote", "add", "origin", str(origin))
    git(project, "push", "--set-upstream", "origin", "main")
    env = os.environ.copy()
    env["LOCALAPPDATA"] = str(state)
    env["GIT_TERMINAL_PROMPT"] = "0"
    return project, origin, env


def run_sync(project: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(project / "Scripts" / "sync_github.py")],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )


def create_remote_commit(tmp_path: Path, origin: Path, name: str, content: str) -> Path:
    peer = tmp_path / f"peer-{name}"
    git(tmp_path, "clone", str(origin), str(peer))
    git(peer, "config", "user.name", "Remote Test")
    git(peer, "config", "user.email", "remote-test@example.invalid")
    (peer / name).write_text(content, encoding="utf-8")
    git(peer, "add", name)
    git(peer, "commit", "-m", f"add {name}")
    git(peer, "push", "origin", "main")
    return peer


def test_local_and_remote_changes_are_merged_then_pushed(
    repository: tuple[Path, Path, dict[str, str]], tmp_path: Path
) -> None:
    project, origin, env = repository
    create_remote_commit(tmp_path, origin, "remote.txt", "remote change\n")
    (project / "local.txt").write_text("local change\n", encoding="utf-8")

    result = run_sync(project, env)

    assert result.returncode == 0, result.stderr
    assert git(project, "status", "--short", "--branch").endswith("origin/main")
    assert (project / "remote.txt").read_text(encoding="utf-8") == "remote change\n"
    assert (project / "local.txt").read_text(encoding="utf-8") == "local change\n"
    parents = git(project, "rev-list", "--parents", "-n", "1", "HEAD").split()
    assert len(parents) == 3
    assert git(tmp_path, "--git-dir", str(origin), "rev-parse", "main") == git(
        project, "rev-parse", "HEAD"
    )


def test_remote_only_change_fast_forwards_local_branch(
    repository: tuple[Path, Path, dict[str, str]], tmp_path: Path
) -> None:
    project, origin, env = repository
    create_remote_commit(tmp_path, origin, "remote.txt", "remote change\n")

    result = run_sync(project, env)

    assert result.returncode == 0, result.stderr
    assert (project / "remote.txt").read_text(encoding="utf-8") == "remote change\n"
    assert git(project, "rev-parse", "HEAD") == git(
        tmp_path, "--git-dir", str(origin), "rev-parse", "main"
    )


def test_conflict_aborts_merge_and_preserves_local_commit(
    repository: tuple[Path, Path, dict[str, str]], tmp_path: Path
) -> None:
    project, origin, env = repository
    create_remote_commit(tmp_path, origin, "README.md", "remote edit\n")
    (project / "README.md").write_text("local edit\n", encoding="utf-8")

    result = run_sync(project, env)

    assert result.returncode == 1
    assert (project / "README.md").read_text(encoding="utf-8") == "local edit\n"
    assert git(project, "status", "--porcelain").strip() == ""
    assert not (project / ".git" / "MERGE_HEAD").exists()
    assert git(project, "log", "-1", "--format=%s").startswith("sync: 自动保存")
    assert git(tmp_path, "--git-dir", str(origin), "show", "main:README.md") == "remote edit"


def test_protected_local_data_is_not_staged_or_pushed(
    repository: tuple[Path, Path, dict[str, str]], tmp_path: Path
) -> None:
    project, origin, env = repository
    private_note = project / "Sources" / "private-note.txt"
    private_note.parent.mkdir()
    private_note.write_text("local data\n", encoding="utf-8")
    (project / ".gitignore").write_text("", encoding="utf-8")

    result = run_sync(project, env)

    assert result.returncode == 1
    assert git(project, "diff", "--cached", "--name-only").strip() == ""
    assert private_note.exists()
    assert git(tmp_path, "--git-dir", str(origin), "rev-parse", "main") == git(
        project, "rev-parse", "HEAD"
    )


def test_local_mcp_evidence_is_not_staged_or_pushed(
    repository: tuple[Path, Path, dict[str, str]], tmp_path: Path
) -> None:
    project, origin, env = repository
    private_evidence = project / "Tests" / "MCP" / "evidence" / "Special" / "result.json"
    private_evidence.parent.mkdir(parents=True)
    private_evidence.write_text("local evidence\n", encoding="utf-8")
    (project / ".gitignore").write_text("", encoding="utf-8")

    result = run_sync(project, env)

    assert result.returncode == 1
    assert git(project, "diff", "--cached", "--name-only").strip() == ""
    assert private_evidence.exists()
    assert git(tmp_path, "--git-dir", str(origin), "rev-parse", "main") == git(
        project, "rev-parse", "HEAD"
    )
