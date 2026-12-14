"""Safely commit, merge, and push project changes to the configured remote."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl


ROOT = Path(__file__).resolve().parents[1]
BRANCH = "main"
REMOTE = "origin"
STATE_DIR = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "YanXiShe"
PROTECTED_ROOTS = {
    "answers",
    "artifacts",
    "backups",
    "config",
    "database",
    "exams",
    "inbox",
    "jobs",
    "logs",
    "questions",
    "reports",
    "sources",
    ".tools",
}
PROTECTED_SUFFIXES = (
    ".sqlite",
    ".sqlite3",
    ".db",
    ".log",
    ".key",
    ".pem",
    ".pfx",
    ".p12",
    ".bak",
    ".local",
)


def get_logger() -> logging.Logger:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("yanxishe.git_sync")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = RotatingFileHandler(
            STATE_DIR / "git-sync.log",
            maxBytes=512 * 1024,
            backupCount=2,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
    return logger


LOG = get_logger()


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", GH_PROMPT_DISABLED="1")
    try:
        result = subprocess.run(
            ["git", "-C", str(ROOT), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            env=env,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        LOG.error("Git could not run (%s).", type(exc).__name__)
        raise
    if check and result.returncode:
        # Keep command output out of logs because remote errors can contain URLs.
        LOG.error("Git %s failed with exit code %s.", args[0], result.returncode)
    return result


def acquire_lock():
    lock_path = STATE_DIR / "git-sync.lock"
    handle = lock_path.open("a+b")
    if handle.tell() == 0:
        handle.write(b"0")
        handle.flush()
    handle.seek(0)
    try:
        if os.name == "nt":
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def release_lock(handle) -> None:
    handle.seek(0)
    if os.name == "nt":
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    handle.close()


def has_git_ref(ref: str) -> bool:
    return git("rev-parse", "--verify", "--quiet", ref, check=False).returncode == 0


def has_operation_in_progress() -> bool:
    for ref in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD"):
        if has_git_ref(ref):
            return True
    for state_dir in ("rebase-apply", "rebase-merge"):
        result = git("rev-parse", "--git-path", state_dir, check=False)
        if result.returncode == 0:
            path = Path(result.stdout.strip())
            if not path.is_absolute():
                path = ROOT / path
            if path.exists():
                return True
    return False


def changed_paths() -> set[str] | None:
    paths: set[str] = set()
    commands = (
        ("diff", "--cached", "--name-only", "--no-renames", "-z"),
        ("diff", "--name-only", "--no-renames", "-z"),
        ("ls-files", "--others", "--exclude-standard", "-z"),
    )
    for command in commands:
        result = git(*command, check=False)
        if result.returncode:
            LOG.error("Unable to inspect local changes.")
            return None
        paths.update(path for path in result.stdout.split("\0") if path)
    return paths


def is_protected_path(path: str) -> bool:
    normalized = path.replace("\\", "/")
    parts = [part.lower() for part in normalized.split("/") if part]
    if not parts:
        return False
    if parts[0] in PROTECTED_ROOTS:
        return True
    if parts[0] == "tests" and len(parts) > 1 and parts[1].startswith("run"):
        return True
    if parts[:3] == ["tests", "mcp", "evidence"]:
        if len(parts) >= 4 and parts[3] in {"2026-12-14", "special", "workspaces"}:
            return True
        if len(parts) == 4 and parts[3] == "jobs.json":
            return True
    if any(part == ".env" or part.startswith(".env.") for part in parts):
        return True
    name = parts[-1]
    if any(name.endswith(suffix) for suffix in PROTECTED_SUFFIXES):
        return True
    return any(marker in name for marker in (".sqlite3-", ".sqlite-", ".db-", ".local."))


def reject_protected_changes() -> bool:
    paths = changed_paths()
    if paths is None:
        return False
    protected = sorted(path for path in paths if is_protected_path(path))
    if protected:
        LOG.error("Sync stopped because protected local data is changed.")
        return False
    return True


def commit_local_changes() -> bool:
    changes = git("status", "--porcelain", "--untracked-files=all")
    if changes.returncode:
        return False
    if not changes.stdout.strip():
        return True
    if not reject_protected_changes():
        return False

    staged = git("add", "-A")
    if staged.returncode or not reject_protected_changes():
        return False
    diff = git("diff", "--cached", "--quiet", check=False)
    if diff.returncode == 0:
        return True
    if diff.returncode != 1:
        LOG.error("Unable to inspect staged changes.")
        return False

    stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    commit = git("commit", "-m", f"sync: 自动保存 {stamp}")
    return commit.returncode == 0


def sync_once() -> bool:
    if not (ROOT / ".git").exists():
        LOG.error("Git repository is not initialized.")
        return False

    branch = git("branch", "--show-current")
    if branch.returncode or branch.stdout.strip() != BRANCH:
        LOG.error("Automatic sync requires the local %s branch.", BRANCH)
        return False
    if has_operation_in_progress():
        LOG.error("Sync paused because another Git operation is in progress.")
        return False

    remote = git("remote", "get-url", REMOTE, check=False)
    if remote.returncode:
        LOG.error("The configured %s remote is unavailable.", REMOTE)
        return False

    if not commit_local_changes():
        return False

    fetch = git(
        "fetch",
        "--quiet",
        REMOTE,
        f"refs/heads/{BRANCH}:refs/remotes/{REMOTE}/{BRANCH}",
        check=False,
    )
    if fetch.returncode:
        LOG.error("Fetch failed. Local commits are preserved and can be synced later.")
        return False
    if not has_git_ref(f"refs/remotes/{REMOTE}/{BRANCH}"):
        LOG.error("The remote %s branch was not found.", BRANCH)
        return False

    merged = git("merge", "--no-edit", f"{REMOTE}/{BRANCH}", check=False)
    if merged.returncode:
        if has_git_ref("MERGE_HEAD"):
            aborted = git("merge", "--abort", check=False)
            if aborted.returncode:
                LOG.error("Merge conflicted and could not be aborted. Local commits remain available.")
            else:
                LOG.error("Merge conflict. Merge was aborted and local commits were preserved.")
        else:
            LOG.error("Merge failed. No force push was attempted.")
        return False

    ahead = git("rev-list", "--count", f"{REMOTE}/{BRANCH}..HEAD", check=False)
    if ahead.returncode:
        LOG.error("Could not compare local and remote commits.")
        return False
    if int(ahead.stdout.strip()):
        pushed = git("push", REMOTE, BRANCH, check=False)
        if pushed.returncode:
            LOG.error("Push failed. No force push was attempted. Run sync again after resolving the cause.")
            return False

    clean = git("status", "--porcelain", "--untracked-files=all")
    if clean.returncode or clean.stdout.strip():
        LOG.error("Sync completed with remaining local changes. Review the working tree.")
        return False
    LOG.info("Project changes are synchronized with %s/%s.", REMOTE, BRANCH)
    return True


def main() -> int:
    lock = acquire_lock()
    if lock is None:
        return 0
    try:
        return 0 if sync_once() else 1
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        LOG.error("Sync stopped safely (%s).", type(exc).__name__)
        return 1
    finally:
        release_lock(lock)


if __name__ == "__main__":
    sys.exit(main())
