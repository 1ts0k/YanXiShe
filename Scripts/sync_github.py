"""Commit and push this project to its configured private GitHub repository."""

from __future__ import annotations

from datetime import datetime
import logging
from logging.handlers import RotatingFileHandler
import msvcrt
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
BRANCH = "main"
REMOTE = "origin"
STATE_DIR = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "YanXiShe"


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
        detail = (result.stderr or result.stdout).strip().replace("\r", " ").replace("\n", " ")
        LOG.error("git %s failed (%s): %s", args[0], result.returncode, detail[:500])
    return result


def acquire_lock():
    lock_path = STATE_DIR / "git-sync.lock"
    handle = lock_path.open("a+b")
    if handle.tell() == 0:
        handle.write(b"0")
        handle.flush()
    handle.seek(0)
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        handle.close()
        return None
    return handle


def sync_once() -> bool:
    if not (ROOT / ".git").exists():
        LOG.error("Git repository is not initialized.")
        return False

    branch = git("branch", "--show-current")
    if branch.returncode or branch.stdout.strip() != BRANCH:
        LOG.error("Automatic sync requires the local %s branch.", BRANCH)
        return False

    changes = git("status", "--porcelain", "--untracked-files=all")
    if changes.returncode:
        return False
    has_changes = bool(changes.stdout.strip())

    ahead = git("rev-list", "--count", f"{REMOTE}/{BRANCH}..HEAD", check=False)
    if ahead.returncode:
        LOG.error("Could not compare the local branch with %s/%s.", REMOTE, BRANCH)
        return False
    pending_commits = int(ahead.stdout.strip())

    if pending_commits or has_changes:
        fetch = git("fetch", "--quiet", REMOTE, BRANCH, check=False)
        if fetch.returncode:
            detail = (fetch.stderr or fetch.stdout).strip().replace("\r", " ").replace("\n", " ")
            LOG.warning("Remote fetch failed; local files remain unchanged: %s", detail[:400])
            return False

        relation = git("merge-base", "--is-ancestor", f"{REMOTE}/{BRANCH}", "HEAD", check=False)
        if relation.returncode:
            LOG.error("Remote has commits missing locally. Sync paused to protect remote work.")
            return False

        ahead = git("rev-list", "--count", f"{REMOTE}/{BRANCH}..HEAD", check=False)
        if ahead.returncode:
            return False
        pending_commits = int(ahead.stdout.strip())
        if pending_commits:
            pushed = git("push", REMOTE, BRANCH)
            if pushed.returncode:
                LOG.error("Push did not complete. The next run will retry without force-pushing.")
                return False
            LOG.info("Pushed previously committed project changes to the private repository.")

    if not has_changes:
        return True

    staged = git("add", "-A")
    if staged.returncode:
        return False
    diff = git("diff", "--cached", "--quiet", check=False)
    if diff.returncode == 0:
        return True
    if diff.returncode != 1:
        LOG.error("Unable to inspect pending changes.")
        return False

    stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    commit = git("commit", "-m", f"sync: 自动保存 {stamp}")
    if commit.returncode:
        return False
    pushed = git("push", REMOTE, BRANCH)
    if pushed.returncode:
        LOG.error("Push did not complete. The next run will retry without force-pushing.")
        return False
    LOG.info("Committed and pushed project changes to the private repository.")
    return True


def main() -> int:
    lock = acquire_lock()
    if lock is None:
        return 0
    try:
        return 0 if sync_once() else 1
    except Exception as exc:
        LOG.error("Sync stopped safely (%s).", type(exc).__name__)
        return 1
    finally:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        lock.close()


if __name__ == "__main__":
    sys.exit(main())
