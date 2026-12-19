"""Turn raw metrics into 0-100 scores, A-F grades, reasons and flags.

Each metric has an (ok, bad) threshold pair. Its penalty is 0 at or below `ok`, rises
linearly to 1.0 at `bad`, and stays at 1.0 beyond. A score is 100 minus the weighted sum
of penalties (weights add up to 1), so it is always within 0-100.
"""

from __future__ import annotations

import re

from .models import ClassMetrics, FileMetrics, FunctionMetrics

# metric attribute -> (label, ok, bad, weight)
FUNCTION_RULES: dict[str, tuple[str, float, float, float]] = {
    "cognitive": ("cognitive", 15, 40, 0.25),
    "ccn": ("CCN", 10, 25, 0.20),
    "sloc": ("length", 30, 100, 0.15),
    "nesting": ("nesting", 3, 6, 0.15),
    "params": ("params", 4, 8, 0.10),
    "exits": ("exits", 4, 10, 0.05),
    # Boolean operators already count toward CCN, so this one stays light.
    "condition_ops": ("boolean ops in one condition", 3, 6, 0.05),
    # Name-based: builtins and methods on other objects count, hence the loose thresholds.
    "fan_out": ("fan-out", 12, 25, 0.05),
}

# Defects rather than degrees of complexity: any nonzero count flags the function and leads
# its reasons, but does not change its score. metric attribute -> label
FUNCTION_DEFECTS: dict[str, str] = {
    "unreachable": "unreachable statements",
}

# A god class is both complex and big: WMC at least GOD_WMC, and either GOD_METHODS methods
# or GOD_SLOC lines. Like defects, it flags (here: the file) without changing any score.
GOD_WMC = 50
GOD_METHODS = 20
GOD_SLOC = 500

# File-level rules; `todo_density` is TODOs per 100 SLOC.
FILE_RULES: dict[str, tuple[str, float, float, float]] = {
    "sloc": ("file length", 400, 1500, 0.40),
    "duplication": ("duplication %", 5, 25, 0.30),
    "function_count": ("functions", 30, 80, 0.20),
    "todo_density": ("TODOs/100 lines", 1, 5, 0.10),
}

# How the file score blends its parts.
FILE_WEIGHT_AVG = 0.70    # SLOC-weighted average of function scores
FILE_WEIGHT_WORST = 0.15  # the worst function, so one monster can't hide in the average
FILE_WEIGHT_FILE = 0.15   # file-level metrics

FLAG_SCORE = 60  # functions scoring below this are flagged
GRADES = ((90, "A"), (75, "B"), (60, "C"), (40, "D"))
MAX_REASONS = 3


def penalty(value: float, ok: float, bad: float) -> float:
    if value <= ok:
        return 0.0
    if value >= bad:
        return 1.0
    return (value - ok) / (bad - ok)


def grade(score: float) -> str:
    for cutoff, letter in GRADES:
        if score >= cutoff:
            return letter
    return "F"


def _fmt(v: float) -> str:
    return f"{v:g}" if isinstance(v, float) else str(v)


def _apply_rules(values: dict, rules: dict) -> tuple[float, list[tuple[float, str]]]:
    total = 0.0
    contributions = []
    for key, (label, ok, bad, weight) in rules.items():
        p = penalty(values[key], ok, bad)
        if p > 0:
            total += weight * p
            contributions.append((weight * p, f"{label} {_fmt(values[key])} (ok ≤{_fmt(ok)})"))
    contributions.sort(key=lambda c: -c[0])
    return max(0.0, 100.0 - 100.0 * total), contributions


def score_function(fn: FunctionMetrics) -> FunctionMetrics:
    values = {k: getattr(fn, k) for k in FUNCTION_RULES}
    score, contributions = _apply_rules(values, FUNCTION_RULES)
    fn.score = round(score, 1)
    fn.grade = grade(fn.score)
    defects = [f"{label} {v}" for k, label in FUNCTION_DEFECTS.items() if (v := getattr(fn, k))]
    fn.reasons = (defects + [text for _, text in contributions])[:MAX_REASONS]
    at_bad = any(values[k] >= bad for k, (_, _, bad, _) in FUNCTION_RULES.items())
    fn.flagged = fn.score < FLAG_SCORE or at_bad or bool(defects)
    return fn


def score_class(cm: ClassMetrics) -> ClassMetrics:
    big = cm.methods >= GOD_METHODS or cm.sloc >= GOD_SLOC
    cm.god_class = cm.wmc >= GOD_WMC and big
    cm.reasons = []
    if cm.god_class:
        cm.reasons.append(f"WMC {cm.wmc} (god ≥{GOD_WMC})")
        if cm.methods >= GOD_METHODS:
            cm.reasons.append(f"{cm.methods} methods (god ≥{GOD_METHODS})")
        if cm.sloc >= GOD_SLOC:
            cm.reasons.append(f"{cm.sloc} lines (god ≥{GOD_SLOC})")
    return cm


def score_file(fm: FileMetrics) -> FileMetrics:
    for fn in fm.functions:
        score_function(fn)
    for cm in fm.classes:
        score_class(cm)
    values = {
        "sloc": fm.sloc,
        "duplication": fm.duplication,
        "function_count": len(fm.functions),
        "todo_density": round(100.0 * fm.todo_count / fm.sloc, 2) if fm.sloc else 0.0,
    }
    # Without functions a file is data (prompts, constants, fixtures), and repeating text
    # there is not repeated logic: its duplication is still measured but not penalized.
    rules = FILE_RULES if fm.functions else {
        k: v for k, v in FILE_RULES.items() if k != "duplication"}
    file_level, contributions = _apply_rules(values, rules)
    reasons = [text for _, text in contributions]

    if fm.functions:
        weights = [max(fn.sloc, 1) for fn in fm.functions]
        avg = sum(fn.score * w for fn, w in zip(fm.functions, weights, strict=True)) / sum(weights)
        worst = min(fm.functions, key=lambda fn: fn.score)
        score = (FILE_WEIGHT_AVG * avg + FILE_WEIGHT_WORST * worst.score
                 + FILE_WEIGHT_FILE * file_level)
        if worst.score < 100:
            reasons.insert(0, f"worst function {worst.name} ({worst.score:g})")
    else:
        score = file_level

    gods = sorted((c for c in fm.classes if c.god_class), key=lambda c: -c.wmc)
    reasons[:0] = [f"god class {c.name} (WMC {c.wmc}, {c.methods} methods)" for c in gods]

    fm.score = round(score, 1)
    fm.grade = grade(fm.score)
    fm.reasons = reasons[:MAX_REASONS]
    fm.flagged_functions = sum(1 for fn in fm.functions if fn.flagged)
    fm.god_classes = len(gods)
    if fm.churn is not None:
        fm.hotspot = round(fm.churn * (100.0 - fm.score), 1)
    return fm


# Test code is listed and scored per file, but left out of the repo score: in most repos it
# is over half the lines, and long flat test functions would decide the grade either way.
TEST_PATH_RE = re.compile(
    r"(^|/)(tests?|__tests__|spec|specs|testdata|testing)/"
    r"|(^|/)test_[^/]*$|_test\.[^/]+$|\.(test|spec)\.[^/]+$|[^/](Test|Tests|Spec)\.(java|kt|cs)$"
)
# The share of function code that sits in flagged functions discounts the average by up
# to this much: an average of mostly clean files otherwise hides a tangled core.
FLAGGED_DISCOUNT = 0.5


def is_test_path(path: str) -> bool:
    return bool(TEST_PATH_RE.search(path))


def repo_scored_files(files: list[FileMetrics]) -> list[FileMetrics]:
    """The files the repo score is made of: source files with functions.

    Files without functions (settings, constants, data) score 100 and only dilute the
    average; tests are left out as above. If that leaves nothing, fall back step by step.
    """
    with_fns = [f for f in files if f.functions]
    return [f for f in with_fns if not is_test_path(f.path)] or with_fns or files


def flagged_share(files: list[FileMetrics]) -> float:
    """SLOC in flagged functions / SLOC in all functions, over `files`."""
    fns = [fn for f in files for fn in f.functions]
    total = sum(max(fn.sloc, 1) for fn in fns)
    return sum(max(fn.sloc, 1) for fn in fns if fn.flagged) / total if total else 0.0


def repo_score(files: list[FileMetrics]) -> float | None:
    """SLOC-weighted mean of the scored files, discounted by the flagged share of their
    function code; None when there is nothing to score."""
    scored = repo_scored_files(files)
    if not scored:
        return None
    weights = [max(f.sloc, 1) for f in scored]
    avg = sum(f.score * w for f, w in zip(scored, weights, strict=True)) / sum(weights)
    return round(avg * (1 - FLAGGED_DISCOUNT * flagged_share(scored)), 1)
