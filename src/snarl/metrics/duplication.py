"""Duplicated-code detection across all analyzed files.

Each file contributes hashes of windows of WINDOW_LINES consecutive significant code lines
(comments and whitespace ignored; string and number literals normalized inside functions;
import, package and namespace lines left out, since many files share them). A window hash
seen at two or more places (in different files, or non-overlapping in the same file) marks
those lines as duplicated.
"""

from __future__ import annotations

from collections import defaultdict

from ..models import AnalysisResult
from .file import WINDOW_LINES


def apply_duplication(results: list[AnalysisResult]) -> None:
    index: dict[bytes, list[tuple[int, int]]] = defaultdict(list)
    for fi, res in enumerate(results):
        for wi, h in enumerate(res.windows):
            index[h].append((fi, wi))

    dup_rows: list[set[int]] = [set() for _ in results]
    for places in index.values():
        if len(places) < 2:
            continue
        multi_file = len({f for f, _ in places}) > 1
        lo, hi = min(w for _, w in places), max(w for _, w in places)
        for fa, wa in places:
            # Needs a partner in another file, or one in this file that doesn't overlap.
            if multi_file or hi - wa >= WINDOW_LINES or wa - lo >= WINDOW_LINES:
                rows = results[fa].sig_rows
                dup_rows[fa].update(rows[wa:wa + WINDOW_LINES])

    for res, rows in zip(results, dup_rows, strict=True):
        m = res.metrics
        m.dup_lines = len(rows)
        m.duplication = round(100.0 * len(rows) / m.sloc, 1) if m.sloc else 0.0
