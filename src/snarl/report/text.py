"""Plain terminal output: aligned columns and ANSI grade colors, stdlib only."""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass

from .common import DEFAULT_TOP, Report, god_classes, sorted_files, worst_functions

GRADE_COLORS = {"A": "32", "B": "36", "C": "33", "D": "35", "F": "1;31"}
GAP = "  "
MIN_SHRINK = 12


def use_color(stream) -> bool:
    return stream.isatty() and "NO_COLOR" not in os.environ


@dataclass
class Col:
    header: str
    values: list[str]
    align: str = "<"        # "<" or ">"
    shrink: int = 0         # 0 = fixed; lower numbers shrink first
    cut_left: bool = False  # truncate from the left (paths), else from the right
    grade_col: bool = False

    @property
    def natural(self) -> int:
        return max([len(self.header), *map(len, self.values)])


def _truncate(s: str, width: int, cut_left: bool) -> str:
    if len(s) <= width:
        return s
    if width <= 1:
        return s[:width]
    return "…" + s[-(width - 1):] if cut_left else s[:width - 1] + "…"


def render_table(cols: list[Col], max_width: int | None, color: bool) -> list[str]:
    widths = [c.natural for c in cols]
    if max_width:
        excess = sum(widths) + len(GAP) * (len(cols) - 1) - max_width
        for i in sorted((i for i, c in enumerate(cols) if c.shrink), key=lambda i: cols[i].shrink):
            if excess <= 0:
                break
            cut = min(excess, max(0, widths[i] - MIN_SHRINK))
            widths[i] -= cut
            excess -= cut

    def cell(col: Col, text: str, width: int, header: bool) -> str:
        text = _truncate(text, width, col.cut_left)
        padded = f"{text:{col.align}{width}}"
        if color and header:
            return f"\033[1m{padded}\033[0m"
        if color and col.grade_col and text[:1] in GRADE_COLORS:
            return f"\033[{GRADE_COLORS[text[:1]]}m{padded}\033[0m"
        return padded

    pairs = list(zip(cols, widths, strict=True))
    lines = [GAP.join(cell(c, c.header, w, True) for c, w in pairs).rstrip()]
    for r in range(len(cols[0].values)):
        lines.append(GAP.join(cell(c, c.values[r], w, False) for c, w in pairs).rstrip())
    return lines


def _bold(s: str, color: bool) -> str:
    return f"\033[1m{s}\033[0m" if color else s


def _summary(report: Report) -> str:
    grades = " ".join(f"{g}:{n}" for g, n in report.grade_counts().items())
    name = report.project or report.root
    line = (f"{name} code health {report.repo_grade} {report.repo_score:g}  ·  "
            f"{len(report.files)} files  ·  {report.function_count} functions  ·  "
            f"{report.flagged_count} flagged  ·  grades {grades}")
    if report.god_class_count:
        n = report.god_class_count
        line += f"  ·  {n} god class{'es' if n > 1 else ''}"
    if report.skipped:
        line += f"  ·  {len(report.skipped)} skipped"
    if report.diff_ref:
        line += f"  ·  changed vs {report.diff_ref}"
    return line


def _file_columns(report: Report, files) -> list[Col]:
    cols = [
        Col("GRADE", [f"{f.grade} {f.score:5.1f}" for f in files], grade_col=True),
        Col("⚠", [f"⚠{f.flagged_functions}" if f.flagged_functions else "" for f in files]),
        Col("SLOC", [str(f.sloc) for f in files], ">"),
        Col("FNS", [str(len(f.functions)) for f in files], ">"),
        Col("MAXCCN", [str(f.max_ccn) for f in files], ">"),
        Col("DUP%", [f"{f.duplication:g}" for f in files], ">"),
    ]
    if report.git:
        cols += [
            Col("CHURN", [str(f.churn or 0) for f in files], ">"),
            Col("HOTSPOT", [f"{f.hotspot or 0:g}" for f in files], ">"),
        ]
    return cols + [
        Col("PATH", [f.path for f in files], shrink=2, cut_left=True),
        Col("WHY", [f.reasons[0] if f.reasons else "" for f in files], shrink=1),
    ]


def _function_columns(pairs) -> list[Col]:
    fns = [fn for _, fn in pairs]
    return [
        Col("GRADE", [f"{fn.grade} {fn.score:5.1f}" for fn in fns], grade_col=True),
        Col("⚠", ["⚠" if fn.flagged else "" for fn in fns]),
        Col("CCN", [str(fn.ccn) for fn in fns], ">"),
        Col("COG", [str(fn.cognitive) for fn in fns], ">"),
        Col("NEST", [str(fn.nesting) for fn in fns], ">"),
        Col("SLOC", [str(fn.sloc) for fn in fns], ">"),
        Col("PRM", [str(fn.params) for fn in fns], ">"),
        Col("LOCATION", [f"{f.path}:{fn.start_line}" for f, fn in pairs],
            shrink=3, cut_left=True),
        Col("FUNCTION", [fn.name for fn in fns], shrink=2),
        Col("WHY", [fn.reasons[0] if fn.reasons else "" for fn in fns], shrink=1),
    ]


def _class_columns(pairs) -> list[Col]:
    classes = [c for _, c in pairs]
    return [
        Col("WMC", [str(c.wmc) for c in classes], ">"),
        Col("METHODS", [str(c.methods) for c in classes], ">"),
        Col("SLOC", [str(c.sloc) for c in classes], ">"),
        Col("LOCATION", [f"{f.path}:{c.start_line}" for f, c in pairs], shrink=3, cut_left=True),
        Col("CLASS", [c.name for c in classes], shrink=2),
    ]


def _dim(s: str, color: bool) -> str:
    return f"\033[2m{s}\033[0m" if color else s


def _cut(rows: list, top: int) -> tuple[list, int]:
    """The first `top` rows (all when top is 0) and how many were left out."""
    shown = rows[:top] if top else rows
    return shown, len(rows) - len(shown)


def _more(hidden: int, noun: str, color: bool) -> list[str]:
    if not hidden:
        return []
    plural = noun if hidden == 1 else noun + ("es" if noun.endswith("s") else "s")
    return [_dim(f"… {hidden} more {plural} (use --top 0 to show all)", color)]


def render(report: Report, view: str = "all", sort: str = "score", top: int = DEFAULT_TOP,
           flagged_only: bool = False, stream=None) -> str:
    stream = stream or sys.stdout
    color = use_color(stream)
    width = shutil.get_terminal_size((120, 24)).columns if stream.isatty() else None
    out = [_bold(_summary(report), color)]

    if view in ("all", "files"):
        files, hidden = _cut(sorted_files(report, sort), top)
        count = f" {len(files)} of {len(files) + hidden}" if hidden else ""
        out += ["", _bold(f"Worst{count} files (sorted by {sort})", color)]
        out += render_table(_file_columns(report, files), width, color) if files else [
            "  (no files)"]
        out += _more(hidden, "file", color)

        # Only when there are any: an empty god-class section is just noise.
        gods, hidden = _cut(god_classes(report), top)
        if gods:
            out += ["", _bold("God classes (sorted by WMC)", color)]
            out += render_table(_class_columns(gods), width, color)
            out += _more(hidden, "god class", color)

    if view in ("all", "functions"):
        pairs, hidden = _cut(worst_functions(report, sort, 0, flagged_only), top)
        total = len(pairs) + hidden
        if flagged_only:
            title = f"Flagged functions: {len(pairs)} of {total}" if hidden else (
                "Flagged functions")
        else:
            title = f"Worst {len(pairs)} of {total} functions" if hidden else "Worst functions"
        out += ["", _bold(f"{title} across all files (sorted by {sort})", color)]
        empty = "  (none)" if flagged_only else "  (no functions)"
        out += render_table(_function_columns(pairs), width, color) if pairs else [empty]
        out += _more(hidden, "function", color)

    return "\n".join(out) + "\n"
