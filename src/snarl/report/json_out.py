"""Machine-readable JSON output."""

from __future__ import annotations

import json

from .common import (
    DEFAULT_TOP,
    Report,
    function_hotspot,
    god_classes,
    sorted_files,
    worst_functions,
)

# 2: summary "score" and "grade" are null when nothing was analyzed (in 1 they were
# always a number and a letter).
SCHEMA_VERSION = 2


def build(report: Report, sort: str = "score", top: int = DEFAULT_TOP,
          flagged_only: bool = False) -> dict:
    """All files (with functions and classes), the worst functions, and the god classes."""
    ranked = worst_functions(report, sort, 0, flagged_only)
    worst = []
    for f, fn in ranked[:top] if top else ranked:
        d = fn.to_dict()
        d["path"] = f.path
        d["hotspot"] = function_hotspot(f, fn)
        worst.append(d)
    return {
        "schema_version": SCHEMA_VERSION,
        "summary": report.summary(),
        "files": [f.to_dict() for f in sorted_files(report, sort)],
        "worst_functions": worst,
        "worst_functions_total": len(ranked),
        "god_classes": [{**c.to_dict(), "path": f.path} for f, c in god_classes(report)],
    }


def render(report: Report, **kwargs) -> str:
    return json.dumps(build(report, **kwargs), indent=2, ensure_ascii=False) + "\n"
