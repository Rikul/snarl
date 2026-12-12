"""Self-contained HTML report (inline CSS and JS, no network access needed)."""

from __future__ import annotations

import json
from datetime import datetime
from importlib.resources import files

from jinja2 import Environment, select_autoescape

from .common import Report
from .json_out import build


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
        payload=payload,
        generated=datetime.fromtimestamp(report.generated_at).strftime("%Y-%m-%d %H:%M"),
    )
