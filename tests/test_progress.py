"""Progress reporting: one rewritten line on stderr, and one call per file analyzed."""

from __future__ import annotations

from snarl.analyzer import analyze_all
from snarl.cli import Progress


def jobs_in(tmp_path, count):
    files = []
    for i in range(count):
        (tmp_path / f"m{i}.py").write_text(f"def f{i}(x):\n    return x + {i}\n")
        files.append((str(tmp_path / f"m{i}.py"), f"m{i}.py", "py"))
    return files


def test_progress_rewrites_a_single_line(capsys):
    """A long run gets one line that is rewritten in place, then cleared."""
    progress = Progress(3)
    for done in (1, 2, 3):
        progress(done, 3)
    progress.clear()
    err = capsys.readouterr().err
    assert err.startswith("\rAnalyzing 1/3 files…")
    assert "\rAnalyzing 3/3 files…" in err
    assert err.endswith("\r") and "\n" not in err  # cleared, and never a second line


def test_analyze_all_reports_progress_for_every_file(tmp_path):
    seen = []
    results, skipped = analyze_all(jobs_in(tmp_path, 3),
                                   progress=lambda done, total: seen.append((done, total)))
    assert len(results) == 3 and not skipped
    assert seen == [(1, 3), (2, 3), (3, 3)]


def test_analyze_all_reports_progress_through_the_pool(tmp_path):
    """Above the parallel threshold the files come back through a process pool."""
    seen = []
    jobs = jobs_in(tmp_path, 20)
    results, skipped = analyze_all(jobs, progress=lambda done, total: seen.append((done, total)))
    assert len(results) == len(jobs) and not skipped
    assert seen == [(n, len(jobs)) for n in range(1, len(jobs) + 1)]
