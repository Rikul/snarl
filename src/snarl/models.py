"""Data classes shared by the analyzer, scorer and reporters."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class FunctionMetrics:
    name: str
    start_line: int
    end_line: int
    sloc: int = 0
    ccn: int = 1
    cognitive: int = 0
    nesting: int = 0
    params: int = 0
    exits: int = 0
    closure_depth: int = 0
    condition_ops: int = 0  # most boolean operators in one condition
    fan_out: int = 0  # distinct functions called
    unreachable: int = 0  # statements after a return/throw/break in the same block
    # Filled in by scoring.
    score: float = 100.0
    grade: str = "A"
    reasons: list[str] = field(default_factory=list)
    flagged: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ClassMetrics:
    name: str
    start_line: int
    end_line: int
    sloc: int = 0
    methods: int = 0
    wmc: int = 0  # weighted methods per class: CCN summed over its methods
    # Filled in by scoring.
    god_class: bool = False
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class FileMetrics:
    path: str
    lang: str
    total_lines: int = 0
    sloc: int = 0
    comment_lines: int = 0
    todo_count: int = 0
    import_count: int = 0
    functions: list[FunctionMetrics] = field(default_factory=list)
    classes: list[ClassMetrics] = field(default_factory=list)
    dup_lines: int = 0
    duplication: float = 0.0
    error: str | None = None
    # Git (None when git is disabled).
    churn: int | None = None
    authors: int | None = None
    last_modified: int | None = None
    hotspot: float | None = None
    # Filled in by scoring.
    score: float = 100.0
    grade: str = "A"
    reasons: list[str] = field(default_factory=list)
    flagged_functions: int = 0
    god_classes: int = 0

    @property
    def max_ccn(self) -> int:
        return max((f.ccn for f in self.functions), default=0)

    @property
    def comment_ratio(self) -> float:
        total = self.comment_lines + self.sloc
        return self.comment_lines / total if total else 0.0

    def to_dict(self, include_functions: bool = True) -> dict:
        d = asdict(self)
        d["max_ccn"] = self.max_ccn
        d["comment_ratio"] = round(self.comment_ratio, 3)
        if not include_functions:
            d.pop("functions")
            d.pop("classes")
        return d


@dataclass
class AnalysisResult:
    """What a worker returns for one file: metrics plus duplication fingerprints."""

    metrics: FileMetrics
    # Row (0-based) of each significant code line, in order.
    sig_rows: list[int] = field(default_factory=list)
    # Stable hash of each window of consecutive significant lines, indexed like sig_rows.
    windows: list[bytes] = field(default_factory=list)
