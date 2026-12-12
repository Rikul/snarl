"""Machine-readable JSON output."""

from __future__ import annotations

import json

from .common import Report, function_hotspot, sorted_files, worst_functions

SCHEMA_VERSION = 1


def build(report: Report, sort: str = "score", top: int = 20,
          flagged_only: bool = False) -> dict:
    """All files (with their functions), plus the repo-wide worst-functions ranking."""
    worst = []
    for f, fn in worst_functions(report, sort, top, flagged_only):
        d = fn.to_dict()
        d["path"] = f.path
        d["hotspot"] = function_hotspot(f, fn)
        worst.append(d)
    return {
        "schema_version": SCHEMA_VERSION,
        "summary": report.summary(),
        "files": [f.to_dict() for f in sorted_files(report, sort)],
        "worst_functions": worst,
    }


def render(report: Report, **kwargs) -> str:
    return json.dumps(build(report, **kwargs), indent=2, ensure_ascii=False) + "\n"
