"""Safe GitHub self-updater for Deadlock Counterbuy.

Design rules:
- Uses standard Git fast-forward pulls (`git pull --ff-only`) so updates never
  destroy local history or force-overwrite user edits.
- Refuses to pull when tracked files have uncommitted local changes.
- Local SQLite database files live under gitignored `data/`, so saved drafts,
  cached matches, and synced assets are preserved across every update.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from .config import APP_VERSION, ROOT_DIR


class UpdaterError(Exception):
    """Structured error raised when an update operation cannot complete safely."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _run_git(args: list[str], cwd: Path, timeout: int = 25) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise UpdaterError("Git is not installed or not on PATH.", status_code=503) from exc
    except subprocess.TimeoutExpired as exc:
        raise UpdaterError("GitHub update check timed out. Check your internet connection.", status_code=504) from exc


def _normalize_repo_url(remote_url: str) -> str:
    url = (remote_url or "").strip()
    if url.startswith("git@github.com:"):
        url = "https://github.com/" + url.removeprefix("git@github.com:")
    if url.endswith(".git"):
        url = url[:-4]
    return url


def get_local_git_info(repo_dir: Path = ROOT_DIR) -> dict[str, Any]:
    """Return local git metadata without making any network requests."""
    if not (repo_dir / ".git").exists():
        return {
            "is_git_repo": False,
            "version": APP_VERSION,
            "branch": "",
            "commit": "",
            "commit_message": "",
            "remote_url": "",
            "repo_web_url": "",
            "dirty": False,
            "dirty_files": [],
        }

    branch_proc = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], repo_dir)
    commit_proc = _run_git(["rev-parse", "--short", "HEAD"], repo_dir)
    msg_proc = _run_git(["log", "-1", "--pretty=%s"], repo_dir)
    remote_proc = _run_git(["remote", "get-url", "origin"], repo_dir)
    status_proc = _run_git(["status", "--porcelain", "--untracked-files=no"], repo_dir)

    remote_url = remote_proc.stdout.strip() if remote_proc.returncode == 0 else ""
    dirty_lines = [line.strip() for line in status_proc.stdout.splitlines() if line.strip()]

    return {
        "is_git_repo": True,
        "version": APP_VERSION,
        "branch": branch_proc.stdout.strip() if branch_proc.returncode == 0 else "main",
        "commit": commit_proc.stdout.strip() if commit_proc.returncode == 0 else "",
        "commit_message": msg_proc.stdout.strip() if msg_proc.returncode == 0 else "",
        "remote_url": remote_url,
        "repo_web_url": _normalize_repo_url(remote_url),
        "dirty": len(dirty_lines) > 0,
        "dirty_files": dirty_lines[:10],
    }


def check_for_updates(repo_dir: Path = ROOT_DIR, remote: str = "origin") -> dict[str, Any]:
    """Fetch remote refs from GitHub and report incoming commits (read-only)."""
    info = get_local_git_info(repo_dir)
    if not info["is_git_repo"]:
        return {
            **info,
            "checked": False,
            "update_available": False,
            "behind_count": 0,
            "ahead_count": 0,
            "remote_commit": "",
            "incoming_commits": [],
            "message": "This copy is not connected to a Git repository.",
        }
    if not info["remote_url"]:
        return {
            **info,
            "checked": False,
            "update_available": False,
            "behind_count": 0,
            "ahead_count": 0,
            "remote_commit": "",
            "incoming_commits": [],
            "message": "No Git remote named 'origin' is configured.",
        }

    branch = info["branch"]
    if branch == "HEAD":
        raise UpdaterError("Detached HEAD state detected. Switch to 'main' to auto-update.", status_code=400)

    fetch_proc = _run_git(["fetch", remote, branch, "--quiet"], repo_dir, timeout=30)
    if fetch_proc.returncode != 0:
        err = (fetch_proc.stderr or fetch_proc.stdout or "Failed to fetch from GitHub.").strip()
        raise UpdaterError(f"Could not check GitHub for updates: {err}", status_code=503)

    remote_ref = f"{remote}/{branch}"
    remote_commit_proc = _run_git(["rev-parse", "--short", remote_ref], repo_dir)
    remote_commit = remote_commit_proc.stdout.strip() if remote_commit_proc.returncode == 0 else ""

    behind_proc = _run_git(["rev-list", "--count", f"HEAD..{remote_ref}"], repo_dir)
    ahead_proc = _run_git(["rev-list", "--count", f"{remote_ref}..HEAD"], repo_dir)

    behind = int(behind_proc.stdout.strip()) if behind_proc.returncode == 0 and behind_proc.stdout.strip().isdigit() else 0
    ahead = int(ahead_proc.stdout.strip()) if ahead_proc.returncode == 0 and ahead_proc.stdout.strip().isdigit() else 0

    incoming: list[dict[str, str]] = []
    if behind > 0:
        log_proc = _run_git(["log", "--pretty=%h||%s||%cs", f"HEAD..{remote_ref}", "-n", "15"], repo_dir)
        if log_proc.returncode == 0:
            for line in log_proc.stdout.splitlines():
                parts = line.split("||")
                if len(parts) == 3:
                    incoming.append({"hash": parts[0], "message": parts[1], "date": parts[2]})

    if behind > 0 and info["dirty"]:
        msg = f"{behind} update(s) available on GitHub, but local tracked files have uncommitted edits. Commit or stash them before updating."
    elif behind > 0:
        msg = f"{behind} new update(s) ready to install from GitHub ({info['commit']} -> {remote_commit})."
    elif ahead > 0:
        msg = f"Up to date with GitHub (you have {ahead} local commit(s) not yet pushed)."
    else:
        msg = "You are running the latest version from GitHub."

    return {
        **info,
        "checked": True,
        "update_available": behind > 0,
        "can_apply": behind > 0 and not info["dirty"],
        "behind_count": behind,
        "ahead_count": ahead,
        "remote_commit": remote_commit,
        "incoming_commits": incoming,
        "message": msg,
    }


def apply_update(
    repo_dir: Path = ROOT_DIR,
    remote: str = "origin",
    install_requirements: bool = True,
) -> dict[str, Any]:
    """Pull fast-forward updates from GitHub safely and optionally update pip dependencies."""
    status = check_for_updates(repo_dir=repo_dir, remote=remote)
    if not status["is_git_repo"]:
        raise UpdaterError("Cannot update: this folder is not a Git repository.", status_code=400)
    if status["dirty"]:
        raise UpdaterError(
            "Update cancelled to protect your local changes: tracked files have uncommitted edits.",
            status_code=409,
        )
    if status["behind_count"] == 0:
        return {
            "ok": True,
            "updated": False,
            "previous_commit": status["commit"],
            "new_commit": status["commit"],
            "changed_files": [],
            "deps_installed": False,
            "restart_required": False,
            "message": "Already up to date with GitHub.",
        }

    old_commit = status["commit"]
    branch = status["branch"]

    pull_proc = _run_git(["pull", "--ff-only", remote, branch], repo_dir, timeout=45)
    if pull_proc.returncode != 0:
        err = (pull_proc.stderr or pull_proc.stdout or "Fast-forward pull failed.").strip()
        raise UpdaterError(f"Update failed safely (nothing overwritten): {err}", status_code=409)

    new_commit_proc = _run_git(["rev-parse", "--short", "HEAD"], repo_dir)
    new_commit = new_commit_proc.stdout.strip() if new_commit_proc.returncode == 0 else old_commit

    diff_proc = _run_git(["diff", "--name-only", f"{old_commit}..{new_commit}"], repo_dir)
    changed_files = [f.strip() for f in diff_proc.stdout.splitlines() if f.strip()] if diff_proc.returncode == 0 else []

    deps_installed = False
    deps_message = ""
    if install_requirements and "requirements.txt" in changed_files:
        req_file = repo_dir / "requirements.txt"
        if req_file.exists():
            pip_proc = subprocess.run(
                [sys.executable, "-m", "pip", "install", "-r", str(req_file)],
                cwd=str(repo_dir),
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            if pip_proc.returncode == 0:
                deps_installed = True
                deps_message = " Python dependencies updated."
            else:
                deps_message = " Warning: requirements.txt changed but pip install failed."

    return {
        "ok": True,
        "updated": True,
        "previous_commit": old_commit,
        "new_commit": new_commit,
        "changed_files": changed_files,
        "deps_installed": deps_installed,
        "restart_required": True,
        "message": f"Updated {old_commit} -> {new_commit} ({len(changed_files)} file(s) changed).{deps_message} Restart the app to load the new code.",
    }


def schedule_process_restart(delay_seconds: float = 0.8) -> None:
    """Spawn a detached replacement process and exit the current server cleanly.

    Used only when the user clicks "Restart & Reload" after installing an update.
    """
    def _restart() -> None:
        time.sleep(delay_seconds)
        script = str(ROOT_DIR / "run.py")
        env = os.environ.copy()
        env["DEADLOCK_NO_BROWSER"] = "1"
        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        subprocess.Popen(
            [sys.executable, script],
            cwd=str(ROOT_DIR),
            env=env,
            creationflags=creationflags,
            close_fds=True,
        )
        os._exit(0)

    threading.Thread(target=_restart, daemon=True).start()
