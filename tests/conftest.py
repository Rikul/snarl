from pathlib import Path

import pytest

from snarl.analyzer import analyze_source
from snarl.scoring import score_file

FIXTURES = Path(__file__).parent / "fixtures"


def analyze(code: str, lang: str = "py", path: str = "x"):
    """Analyze a source string and return scored FileMetrics."""
    result = analyze_source(code.encode(), path, lang)
    return score_file(result.metrics)


def fn(metrics, name):
    return next(f for f in metrics.functions if f.name == name)


def stderr(result) -> str:
    """What the run wrote to stderr. Click 8.1 mixes it into `output`; later ones keep it."""
    return getattr(result, "stderr", None) or result.output


@pytest.fixture
def fixtures_dir():
    return FIXTURES
