"""File-level metrics derived from the walk: SLOC, comments, TODOs, imports, fingerprints."""

from __future__ import annotations

import hashlib
import re

from ..languages.spec import LanguageSpec
from .function import WalkResult

TODO_RE = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b")

# Duplication fingerprints: a window is this many consecutive "significant" code lines
# (lines with at least MIN_LINE_TOKENS tokens, so lone braces and `end` are ignored).
WINDOW_LINES = 6
MIN_LINE_TOKENS = 3


def _digest(data: bytes) -> bytes:
    return hashlib.blake2b(data, digest_size=8).digest()


def file_stats(walk: WalkResult, spec: LanguageSpec, src: bytes) -> dict:
    code = walk.code_rows
    comment_rows = walk.comment_rows
    sloc = sum(code)
    comment_lines = sum(1 for c, m in zip(code, comment_rows, strict=True) if m and not c)
    todos = sum(len(TODO_RE.findall(t)) for t in walk.comments)
    imports = walk.import_count
    if spec.import_regex is not None:
        imports += len(spec.import_regex.findall(src.decode("utf-8", "replace")))
    return {
        "total_lines": len(code),
        "sloc": sloc,
        "comment_lines": comment_lines,
        "todo_count": todos,
        "import_count": imports,
    }


def fingerprints(walk: WalkResult) -> tuple[list[int], list[bytes]]:
    """Return (rows of significant lines, hash of each window starting at that line)."""
    skip = walk.boilerplate_rows
    rows = sorted(r for r, toks in walk.line_tokens.items()
                  if len(toks) >= MIN_LINE_TOKENS and r not in skip)
    line_hashes = [_digest(b"\x1f".join(walk.line_tokens[r])) for r in rows]
    windows = [
        _digest(b"".join(line_hashes[i:i + WINDOW_LINES]))
        for i in range(len(line_hashes) - WINDOW_LINES + 1)
    ]
    return rows, windows
