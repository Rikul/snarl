"""Plain terminal output: aligned columns and ANSI grade colors, stdlib only."""

from __future__ import annotations

import os
import shutil
import sys
import textwrap
from dataclasses import dataclass

from .common import DEFAULT_TOP, Report, god_classes, sorted_files, worst_functions

GRADE_COLORS = {"A": "32", "B": "36", "C": "33", "D": "35", "F": "1;31"}
GAP = "  "
SEP = "  ·  "
MIN_SHRINK = 12  # a truncatable column keeps this much before the last resort pass
MIN_PATH = 24    # a path column keeps this much, so it stays recognisable
HARD_MIN = 4     # below both floors, a column may still be cut this far: no overflow, ever


def use_color(stream) -> bool:
    return stream.isatty() and "NO_COLOR" not in os.environ


@dataclass
class Col:
    header: str
    values: list[str]
    align: str = "<"        # "<" or ">"
    shrink: int = 0         # 0 = fixed; lower numbers are truncated first
    cut_left: bool = False  # truncate from the left (paths), else from the right
    grade_col: bool = False
    drop: int = 0           # 0 = always kept; else dropped whole, highest first

    @property
    def natural(self) -> int:
        return max([len(self.header), *map(len, self.values)])


def _count(n: int, noun: str, plural: str | None = None) -> str:
    return f"1 {noun}" if n == 1 else f"{n} {plural or noun + 's'}"


def _wrap(text: str, width: int | None) -> list[str]:
    """Break a line of prose at spaces, splitting only tokens wider than the terminal."""
    if not width or len(text) <= width:
        return [text]
    return textwrap.wrap(text, width, break_long_words=True, break_on_hyphens=False) or [text]


def _truncate(s: str, width: int, cut_left: bool) -> str:
    if len(s) <= width:
        return s
    if width <= 1:
        return s[:width]
    return "…" + s[-(width - 1):] if cut_left else s[:width - 1] + "…"


def _layout(cols: list[Col], max_width: int | None) -> list[tuple[Col, int]]:
    """Choose the columns to print and how wide each one is.

    When the table does not fit, whole low-priority columns are dropped (highest `drop`
    first) rather than squeezing every column a little: a path cut to `…arl/cli.py` tells
    the reader nothing, while a missing `DUP%` column is obvious. Only when nothing is left
    to drop are the flexible columns (paths, names) truncated, paths last.
    """
    def total(cs: list[Col]) -> int:
        return sum(c.natural for c in cs) + len(GAP) * (len(cs) - 1)

    kept = list(cols)
    if max_width is not None:
        for col in sorted((c for c in cols if c.drop), key=lambda c: -c.drop):
            if total(kept) <= max_width:
                break
            kept.remove(col)

    widths = [c.natural for c in kept]
    if max_width is not None and total(kept) > max_width:
        excess = total(kept) - max_width
        flexible = sorted((i for i, c in enumerate(kept) if c.shrink),
                          key=lambda i: kept[i].shrink)
        # First down to the floors (a path keeps MIN_PATH, other columns MIN_SHRINK)...
        for i in flexible:
            if excess <= 0:
                break
            floor = MIN_PATH if kept[i].cut_left else MIN_SHRINK
            cut = min(excess, max(0, widths[i] - floor))
            widths[i] -= cut
            excess -= cut
        # ... then below them, rather than print a row wider than the terminal.
        for i in flexible:
            if excess <= 0:
                break
            cut = min(excess, max(0, widths[i] - HARD_MIN))
            widths[i] -= cut
            excess -= cut
    return list(zip(kept, widths, strict=True))


def render_table(cols: list[Col], max_width: int | None, color: bool) -> list[str]:
    pairs = _layout(cols, max_width)

    def cell(col: Col, text: str, width: int, header: bool) -> str:
        text = _truncate(text, width, col.cut_left)
        padded = f"{text:{col.align}{width}}"
        if color and header:
            return f"\033[1m{padded}\033[0m"
        if color and col.grade_col and text[:1] in GRADE_COLORS:
            return f"\033[{GRADE_COLORS[text[:1]]}m{padded}\033[0m"
        return padded

    lines = [GAP.join(cell(c, c.header, w, True) for c, w in pairs).rstrip()]
    for r in range(len(cols[0].values)):
        lines.append(GAP.join(cell(c, c.values[r], w, False) for c, w in pairs).rstrip())
    return lines


def _bold(s: str, color: bool) -> str:
    return f"\033[1m{s}\033[0m" if color else s


def _basis(report: Report) -> str:
    b = report.score_basis()
    text = f"{b['flagged_code_share']:.0%} of function code flagged"
    return text + (f", {_count(b['tests_excluded'], 'test file')} not scored"
                   if b["tests_excluded"] else "")


def _summary_lines(report: Report, width: int | None) -> list[str]:
    """The summary, split at its separators so it fits the terminal (B3: it never wrapped)."""
    name = report.project or report.root
    if not report.has_files:
        segments = [f"{name} code health —", "no files analyzed"]
    else:
        grades = " ".join(f"{g}:{n}" for g, n in report.grade_counts().items())
        segments = [
            f"{name} code health {report.repo_grade} {report.repo_score:g}",
            _basis(report),
            _count(len(report.files), "file"),
            _count(report.function_count, "function"),
            f"{report.flagged_count} flagged",
        ]
        if report.god_class_count:
            segments.append(_count(report.god_class_count, "god class", "god classes"))
        segments.append(f"grades {grades}")
    if report.git and report.since:
        segments.append(f"churn since {report.since}")
    if report.skipped:
        segments.append(_count(len(report.skipped), "skipped file"))

    # The separator is dropped at a line break, which is what a wrapped list wants.
    return _wrap(SEP.join(segments), width)


def _file_columns(report: Report, files) -> list[Col]:
    cols = [
        Col("GRADE", [f"{f.grade} {f.score:5.1f}" for f in files], grade_col=True),
        Col("⚠", [f"⚠{f.flagged_functions}" if f.flagged_functions else "" for f in files],
            drop=1),
        Col("SLOC", [str(f.sloc) for f in files], ">", drop=2),
        Col("FNS", [str(len(f.functions)) for f in files], ">", drop=4),
        Col("MAXCCN", [str(f.max_ccn) for f in files], ">", drop=5),
        Col("DUP%", [f"{f.duplication:g}" for f in files], ">", drop=6),
    ]
    if report.git:
        cols += [
            Col("CHURN", [str(f.churn or 0) for f in files], ">", drop=7),
            Col("HOTSPOT", [f"{f.hotspot or 0:g}" for f in files], ">", drop=7),
        ]
    return cols + [
        Col("PATH", [f.path for f in files], shrink=2, cut_left=True),
        Col("WHY", ["; ".join(f.reasons) for f in files], drop=9),
    ]


def _function_columns(pairs) -> list[Col]:
    fns = [fn for _, fn in pairs]
    return [
        Col("GRADE", [f"{fn.grade} {fn.score:5.1f}" for fn in fns], grade_col=True),
        Col("⚠", ["⚠" if fn.flagged else "" for fn in fns], drop=2),
        Col("CCN", [str(fn.ccn) for fn in fns], ">", drop=3),
        Col("COG", [str(fn.cognitive) for fn in fns], ">", drop=4),
        Col("NEST", [str(fn.nesting) for fn in fns], ">", drop=5),
        Col("SLOC", [str(fn.sloc) for fn in fns], ">", drop=3),
        Col("PRM", [str(fn.params) for fn in fns], ">", drop=6),
        # Dropped last among the optional columns: a name with no location beats two
        # columns both cut to fragments.
        Col("LOCATION", [f"{f.path}:{fn.start_line}" for f, fn in pairs],
            shrink=3, cut_left=True, drop=1),
        Col("FUNCTION", [fn.name for fn in fns], shrink=2),
        Col("WHY", ["; ".join(fn.reasons) for fn in fns], drop=9),
    ]


def _class_columns(pairs) -> list[Col]:
    classes = [c for _, c in pairs]
    return [
        Col("WMC", [str(c.wmc) for c in classes], ">", drop=4),
        Col("METHODS", [str(c.methods) for c in classes], ">", drop=5),
        Col("SLOC", [str(c.sloc) for c in classes], ">", drop=6),
        Col("LOCATION", [f"{f.path}:{c.start_line}" for f, c in pairs], drop=2),
        Col("CLASS", [c.name for c in classes], shrink=2),
    ]


def _dim(s: str, color: bool) -> str:
    return f"\033[2m{s}\033[0m" if color else s


def _cut(rows: list, top: int) -> tuple[list, int]:
    """The first `top` rows (all when top is 0) and how many were left out."""
    shown = rows[:top] if top else rows
    return shown, len(rows) - len(shown)


def _heading(text: str, width: int | None, color: bool) -> list[str]:
    return [_bold(line, color) for line in _wrap(text, width)]


def _more(hidden: int, noun: str, width: int | None, color: bool) -> list[str]:
    if not hidden:
        return []
    plural = noun if hidden == 1 else noun + ("es" if noun.endswith("s") else "s")
    return [_dim(line, color)
            for line in _wrap(f"… {hidden} more {plural} (use --top 0 to show all)", width)]


def render(report: Report, view: str = "all", sort: str = "score", top: int = DEFAULT_TOP,
           flagged_only: bool = False, stream=None) -> str:
    stream = stream or sys.stdout
    color = use_color(stream)
    width = shutil.get_terminal_size((120, 24)).columns if stream.isatty() else None
    out = [_bold(line, color) for line in _summary_lines(report, width)]

    if view in ("all", "files"):
        files, hidden = _cut(sorted_files(report, sort), top)
        count = f" {len(files)} of {len(files) + hidden}" if hidden else ""
        out += ["", *_heading(f"Worst{count} files (sorted by {sort})", width, color)]
        out += render_table(_file_columns(report, files), width, color) if files else [
            "  (no files)"]
        out += _more(hidden, "file", width, color)

        # Only when there are any: an empty god-class section is just noise.
        gods, hidden = _cut(god_classes(report), top)
        if gods:
            out += ["", *_heading("God classes (sorted by WMC)", width, color)]
            out += render_table(_class_columns(gods), width, color)
            out += _more(hidden, "god class", width, color)

    if view in ("all", "functions"):
        pairs, hidden = _cut(worst_functions(report, sort, 0, flagged_only), top)
        total = len(pairs) + hidden
        if flagged_only:
            title = f"Flagged functions: {len(pairs)} of {total}" if hidden else (
                "Flagged functions")
        else:
            title = f"Worst {len(pairs)} of {total} functions" if hidden else "Worst functions"
        out += ["", *_heading(f"{title} across all files (sorted by {sort})", width, color)]
        empty = "  (none)" if flagged_only else "  (no functions)"
        out += render_table(_function_columns(pairs), width, color) if pairs else [empty]
        out += _more(hidden, "function", width, color)

    return "\n".join(out) + "\n"
