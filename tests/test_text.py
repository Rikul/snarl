"""Terminal rendering: which columns survive a narrow terminal, and the summary line."""

from __future__ import annotations

import os
import re

import pytest

from snarl.cli import build_report
from snarl.report import text

TANGLED = "def tangled(x):\n    y = 0\n" + "\n".join(
    f"    if x == {i}:\n        y += {i}" for i in range(29)) + "\n    return y\n"


class Tty:
    """A stream that claims to be a terminal, so the renderer applies a width."""

    def isatty(self) -> bool:
        return True


@pytest.fixture
def report(tmp_path):
    """Three files with paths long enough that the columns cannot all fit."""
    root = tmp_path / "proj"
    deep = root / "src" / "snarl" / "report" / "renderers"
    deep.mkdir(parents=True)
    for name in ("text_renderer.py", "json_renderer.py"):
        (deep / name).write_text(TANGLED)
    (root / "top_level_module.py").write_text("def ok():\n    return 1\n")
    return build_report(root, since="1 year", langs=None, excludes=())


def render_at(monkeypatch, report, columns: int, **kwargs) -> str:
    monkeypatch.setattr(text.shutil, "get_terminal_size",
                        lambda *a, **k: os.terminal_size((columns, 24)))
    return text.render(report, stream=Tty(), **kwargs)


ANSI = re.compile(r"\x1b\[[0-9;]*m")


def plain(output: str) -> str:
    """The text as the terminal shows it, without the ANSI sequences (they take no room)."""
    return ANSI.sub("", output)


def fits(output: str, columns: int) -> bool:
    return all(len(line) <= columns for line in plain(output).splitlines())


@pytest.mark.parametrize("columns", [30, 40, 50, 60, 80, 100, 120, 200])
def test_no_line_is_wider_than_the_terminal(monkeypatch, report, columns):
    assert fits(render_at(monkeypatch, report, columns), columns)


def test_narrow_terminal_drops_columns_and_keeps_the_path(monkeypatch, report):
    out = render_at(monkeypatch, report, 60)
    assert "DUP%" not in out and "MAXCCN" not in out  # dropped whole...
    assert "src/snarl/report/renderers/text_renderer.py" in out  # ...not the path
    assert "GRADE" in out and "PATH" in out  # the columns that always stay


def test_wide_terminal_keeps_every_column(monkeypatch, report):
    out = render_at(monkeypatch, report, 200)
    for header in ("GRADE", "SLOC", "FNS", "MAXCCN", "DUP%", "PATH", "WHY"):
        assert header in out


def test_the_why_column_shows_every_reason(monkeypatch, report):
    """Reasons are ranked by weight, so the first is rarely the whole story."""
    out = plain(render_at(monkeypatch, report, 200))
    row = next(line for line in out.splitlines() if "text_renderer.py" in line)
    cell = row.split("text_renderer.py", 1)[1]
    assert "worst function tangled" in cell and "duplication" in cell


def test_summary_wraps_instead_of_overflowing(monkeypatch, report):
    out = plain(render_at(monkeypatch, report, 40))
    first, *rest = out.splitlines()
    assert "proj code health" in first
    assert len(rest) > 0 and fits(out, 40)


def test_path_column_keeps_a_recognisable_minimum(monkeypatch, report):
    """At 30 columns something has to give, but the tail of a path stays readable."""
    files = plain(render_at(monkeypatch, report, 30)).split("Worst functions")[0]
    rows = [line.split()[-1] for line in files.splitlines() if re.match(r"^[A-F] +\d", line)]
    truncated = [path for path in rows if path.startswith("…")]
    assert len(truncated) == 2  # the two deep paths
    assert all(len(path) >= 20 for path in truncated)
    assert "top_level_module.py" in rows  # short enough to be left alone


def test_empty_report_says_so(tmp_path, monkeypatch):
    empty = tmp_path / "empty"
    empty.mkdir()
    report = build_report(empty, since="1 year", langs=None, excludes=())
    out = render_at(monkeypatch, report, 100)
    assert "code health —" in out and "no files analyzed" in out
    assert "A 100" not in out
    assert "(no files)" in out and "(no functions)" in out


def test_long_unbroken_token_wraps_to_terminal_width(tmp_path, monkeypatch):
    root = tmp_path / ("very_long_project_name_" * 3)
    root.mkdir()
    (root / "a.py").write_text("x = 1\n")
    report = build_report(root, since="1 year", langs=None, excludes=())
    assert fits(render_at(monkeypatch, report, 30), 30)
