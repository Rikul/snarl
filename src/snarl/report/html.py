"""Self-contained HTML report (inline CSS and JS, no network access needed)."""

from __future__ import annotations

import json
from datetime import datetime
from importlib.resources import files

from jinja2 import Environment, select_autoescape

from .. import scoring
from ..models import FileMetrics
from .common import Report, sorted_files

NOSCRIPT_ROWS = 20  # worst files listed in the <noscript> fallback table

# What the page reads. A big repository repeats each of these tens of thousands of times, so
# functions are written as bare rows in this order, with the names given once.
FUNCTION_FIELDS = ("name", "start_line", "sloc", "ccn", "cognitive", "nesting", "params",
                   "exits", "condition_ops", "fan_out", "unreachable", "score", "grade",
                   "flagged")
CLASS_FIELDS = ("name", "start_line", "sloc", "methods", "wmc", "god_class")
UNUSED_FILE_FIELDS = ("total_lines", "todo_count", "dup_lines", "error", "authors",
                      "reasons", "god_classes")


def is_perfect(f: FileMetrics) -> bool:
    """Scores 100 with nothing to look at. Unreachable code and god classes are flagged
    without lowering the score, so a file that has either is not perfect."""
    return f.score >= 100 and not f.flagged_functions and not f.god_classes


def _file_data(f: FileMetrics) -> dict:
    d = {k: v for k, v in f.to_dict(include_functions=False).items()
         if k not in UNUSED_FILE_FIELDS}
    d["functions"] = [[getattr(fn, k) for k in FUNCTION_FIELDS] for fn in f.functions]
    d["classes"] = [{k: getattr(c, k) for k in CLASS_FIELDS} for c in f.classes]
    return d


def render(report: Report, all_files: bool = False) -> str:
    """The page. Files that score 100 are counted but not listed unless `all_files`: there
    is nothing to refactor in them, and a big repository has thousands."""
    listed = [f for f in sorted_files(report) if all_files or not is_perfect(f)]
    summary = report.summary()
    data = {"summary": summary, "function_fields": FUNCTION_FIELDS,
            "files": [_file_data(f) for f in listed]}
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    env = Environment(autoescape=select_autoescape(["html", "j2"]))
    template = env.from_string(
        files("snarl.report").joinpath("templates/report.html.j2").read_text("utf-8")
    )
    return template.render(
        summary=summary,
        # `listed` is sorted worst-first, so this is the same ranking the page opens with.
        top_files=listed[:NOSCRIPT_ROWS],
        omitted=len(report.files) - len(listed),
        payload=payload,
        grade_cutoffs=[list(g) for g in scoring.GRADES],
        # Thresholds for the column tooltips, so they always match the scoring.
        rules={
            "function": {k: [ok, bad] for k, (_, ok, bad, _) in scoring.FUNCTION_RULES.items()},
            "file": {k: [ok, bad] for k, (_, ok, bad, _) in scoring.FILE_RULES.items()},
            "flag_score": scoring.FLAG_SCORE,
            "god": {"wmc": scoring.GOD_WMC, "methods": scoring.GOD_METHODS,
                    "sloc": scoring.GOD_SLOC},
        },
        generated=datetime.fromtimestamp(report.generated_at).strftime("%Y-%m-%d %H:%M"),
    )
