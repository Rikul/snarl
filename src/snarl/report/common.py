"""The assembled report and the sorting/selection every output format shares."""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field

from ..models import ClassMetrics, FileMetrics, FunctionMetrics
from ..scoring import GRADES, flagged_share, is_test_path, repo_scored_files

SORTS = ("score", "hotspot", "ccn", "loc")
DEFAULT_TOP = 40  # rows per section unless --top says otherwise


@dataclass
class Report:
    root: str
    files: list[FileMetrics]
    # None when no file could be analyzed: there is no score to report, and calling an
    # empty analysis "A 100" would be a lie.
    repo_score: float | None
    repo_grade: str | None = None
    git: bool = False
    since: str | None = None
    project: str = ""  # what the report is about: repo name, plus the subfolder analyzed
    path: str = ""     # the analyzed path, absolute
    skipped: list[tuple[str, str]] = field(default_factory=list)
    generated_at: float = field(default_factory=time.time)

    @property
    def has_files(self) -> bool:
        return bool(self.files)

    @property
    def function_count(self) -> int:
        return sum(len(f.functions) for f in self.files)

    @property
    def flagged_count(self) -> int:
        return sum(f.flagged_functions for f in self.files)

    @property
    def class_count(self) -> int:
        return sum(len(f.classes) for f in self.files)

    @property
    def god_class_count(self) -> int:
        return sum(f.god_classes for f in self.files)

    @property
    def sloc(self) -> int:
        return sum(f.sloc for f in self.files)

    def score_basis(self) -> dict:
        """What the repo score is made of: how many files, how many tests were left out,
        and the share of their function code that is in flagged functions."""
        scored = repo_scored_files(self.files)
        return {
            "files": len(scored),
            "tests_excluded": sum(1 for f in self.files if f.functions and is_test_path(f.path)
                                  and f not in scored),
            "flagged_code_share": round(flagged_share(scored), 3),
        }

    def grade_counts(self) -> dict[str, int]:
        counts = Counter(f.grade for f in self.files)
        return {g: counts.get(g, 0) for g in [*(letter for _, letter in GRADES), "F"]}

    def summary(self) -> dict:
        return {
            "root": self.root,
            "project": self.project,
            "path": self.path,
            "score": self.repo_score,
            "grade": self.repo_grade,
            "score_basis": self.score_basis() if self.has_files else None,
            "files": len(self.files),
            "functions": self.function_count,
            "flagged_functions": self.flagged_count,
            "classes": self.class_count,
            "god_classes": self.god_class_count,
            "sloc": self.sloc,
            "grades": self.grade_counts(),
            "git": self.git,
            "since": self.since if self.git else None,
            "skipped": [{"path": p, "reason": r} for p, r in self.skipped],
            "generated_at": int(self.generated_at),
        }


def function_hotspot(file: FileMetrics, fn: FunctionMetrics) -> float | None:
    if file.churn is None:
        return None
    return round(file.churn * (100.0 - fn.score), 1)


def sorted_files(report: Report, sort: str = "score", top: int = 0) -> list[FileMetrics]:
    keys = {
        "score": lambda f: (f.score, -f.sloc, f.path),
        "hotspot": lambda f: (-(f.hotspot or 0), f.score, f.path),
        "ccn": lambda f: (-f.max_ccn, f.score, f.path),
        "loc": lambda f: (-f.sloc, f.score, f.path),
    }
    files = sorted(report.files, key=keys[sort])
    return files[:top] if top else files


def worst_functions(
    report: Report, sort: str = "score", top: int = 0, flagged_only: bool = False
) -> list[tuple[FileMetrics, FunctionMetrics]]:
    """Functions ranked across all files, independent of how their files score."""
    pairs = [(f, fn) for f in report.files for fn in f.functions
             if fn.flagged or not flagged_only]
    keys = {
        "score": lambda p: (p[1].score, -p[1].sloc, p[0].path, p[1].start_line),
        "hotspot": lambda p: (-(function_hotspot(*p) or 0), p[1].score, p[0].path),
        "ccn": lambda p: (-p[1].ccn, p[1].score, p[0].path),
        "loc": lambda p: (-p[1].sloc, p[1].score, p[0].path),
    }
    pairs.sort(key=keys[sort])
    return pairs[:top] if top else pairs


def god_classes(report: Report) -> list[tuple[FileMetrics, ClassMetrics]]:
    """God classes across all files, most complex (highest WMC) first."""
    pairs = [(f, c) for f in report.files for c in f.classes if c.god_class]
    pairs.sort(key=lambda p: (-p[1].wmc, -p[1].sloc, p[0].path, p[1].start_line))
    return pairs
