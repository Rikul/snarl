"""Optional git integration: file listing, churn, authors, changed files.

Shells out to the `git` binary; nothing here is needed when git support is off.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


class GitError(RuntimeError):
    pass


def _git(cwd: Path, *args: str) -> str:
    try:
        proc = subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True, check=False,
        )
    except FileNotFoundError as e:
        raise GitError("git is not installed") from e
    if proc.returncode != 0:
        raise GitError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc.stdout


def repo_root(path: Path) -> Path | None:
    """Top-level directory of the repository containing `path`, or None."""
    start = path if path.is_dir() else path.parent
    try:
        return Path(_git(start, "rev-parse", "--show-toplevel").strip()).resolve()
    except GitError:
        return None


def list_files(root: Path, path: Path) -> list[Path]:
    """Tracked plus untracked-but-not-ignored files under `path`."""
    out = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
               str(path.resolve()))
    return [root / p for p in out.split("\0") if p]


def changed_files(root: Path, ref: str) -> set[Path]:
    """Files changed between `ref` and the working tree, plus untracked files."""
    diff = _git(root, "diff", "--name-only", "-z", "--diff-filter=ACMR", ref, "--")
    untracked = _git(root, "ls-files", "-z", "--others", "--exclude-standard")
    return {(root / p).resolve() for p in (diff + untracked).split("\0") if p}


@dataclass
class FileHistory:
    commits: int = 0
    authors: int = 0
    last_modified: int | None = None  # unix time


def history(root: Path, since: str) -> dict[Path, FileHistory]:
    """Commits, distinct authors and last commit time per file within `since`."""
    out = _git(root, "log", f"--since={since}", "--no-merges", "--name-only",
               "--format=%x00%ae%x09%ct", "--")
    commits: dict[Path, int] = {}
    authors: dict[Path, set[str]] = {}
    last: dict[Path, int] = {}
    author, ts = "", 0
    for line in out.splitlines():
        if line.startswith("\0"):
            author, _, t = line[1:].partition("\t")
            ts = int(t or 0)
        elif line.strip():
            p = (root / line.strip()).resolve()
            commits[p] = commits.get(p, 0) + 1
            authors.setdefault(p, set()).add(author)
            last[p] = max(last.get(p, 0), ts)
    return {
        p: FileHistory(commits=c, authors=len(authors[p]), last_modified=last[p])
        for p, c in commits.items()
    }
