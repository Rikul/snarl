"""Self-contained HTML report (inline CSS and JS, no network access needed)."""

from __future__ import annotations

import json
from datetime import datetime
from importlib.resources import files

from jinja2 import Environment, select_autoescape

from .. import scoring
from .common import Report
from .json_out import build

NOSCRIPT_ROWS = 20  # worst files listed in the <noscript> fallback table


def render(report: Report, **_ignored) -> str:
    # Every function goes in, so the page can sort and filter them all.
    data = build(report, sort="score", top=0)
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    env = Environment(autoescape=select_autoescape(["html", "j2"]))
    template = env.from_string(
        files("snarl.report").joinpath("templates/report.html.j2").read_text("utf-8")
    )
    return template.render(
        summary=data["summary"],
        # `files` is sorted worst-first, so this is the same ranking the page opens with.
        top_files=data["files"][:NOSCRIPT_ROWS],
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
