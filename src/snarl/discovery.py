"""Find the source files to analyze."""

from __future__ import annotations

import os
from pathlib import Path

import pathspec

from .languages.registry import spec_for_path

BUILTIN_EXCLUDES = (
    ".git/", "node_modules/", "vendor/", "dist/", "build/", "target/", "out/",
    ".venv/", "venv/", "env/", "__pycache__/", ".tox/", ".mypy_cache/", ".pytest_cache/",
    ".next/", ".nuxt/", "coverage/", "bower_components/", "Pods/", ".gradle/", ".idea/",
    "*.min.js", "*.min.css", "*.bundle.js", "*.pb.go", "*_pb2.py", "*.d.ts",
)


def _gitignore_spec(root: Path) -> pathspec.GitIgnoreSpec | None:
    gi = root / ".gitignore"
    if not gi.is_file():
        return None
    return pathspec.GitIgnoreSpec.from_lines(gi.read_text(errors="replace").splitlines())


def _walk(root: Path, ignored):
    """Walk the tree, not descending into directories that `ignored(rel + "/")` rejects."""
    for dirpath, dirnames, filenames in os.walk(root):
        base = Path(dirpath).relative_to(root).as_posix()
        prefix = "" if base == "." else base + "/"
        dirnames[:] = sorted(d for d in dirnames if not ignored(f"{prefix}{d}/"))
        for name in sorted(filenames):
            yield Path(dirpath, name)


def discover(
    root: Path,
    excludes: tuple[str, ...] = (),
    langs: set[str] | None = None,
    git_files: list[Path] | None = None,
) -> list[tuple[str, str, str]]:
    """Return jobs (absolute path, path relative to root, language name).

    `git_files` (absolute paths from `git ls-files`) replaces the directory walk; it
    already honours every .gitignore. Otherwise the tree is walked and root/.gitignore
    is applied. Built-in excludes and `excludes` apply either way.
    """
    root = root.resolve()
    if root.is_file():
        spec = spec_for_path(root.name)
        if spec is None or (langs and spec.name not in langs):
            return []
        return [(str(root), root.name, spec.name)]

    exclude = pathspec.GitIgnoreSpec.from_lines([*BUILTIN_EXCLUDES, *excludes])
    gitignore = None if git_files is not None else _gitignore_spec(root)

    def ignored(rel: str) -> bool:
        return exclude.match_file(rel) or bool(gitignore and gitignore.match_file(rel))

    candidates = git_files if git_files is not None else _walk(root, ignored)

    jobs = []
    for path in candidates:
        try:
            rel = path.relative_to(root).as_posix()
        except ValueError:
            continue
        spec = spec_for_path(rel)
        if spec is None or (langs and spec.name not in langs):
            continue
        if ignored(rel):
            continue
        if not path.is_file():
            continue
        jobs.append((str(path), rel, spec.name))
    jobs.sort(key=lambda j: j[1])
    return jobs
