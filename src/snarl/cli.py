"""Command-line entry point."""

from __future__ import annotations

import sys
from pathlib import Path

import click

from . import __version__
from . import git as gitmod
from .analyzer import analyze_all
from .discovery import discover
from .languages.registry import resolve_langs
from .metrics.duplication import apply_duplication
from .report import html, json_out, text
from .report.common import DEFAULT_TOP, SORTS, Report
from .scoring import grade, repo_score, score_file

DEFAULT_HTML_OUTPUT = "snarl-report.html"
PROGRESS_MIN_FILES = 200  # below this, an analysis is quick enough to stay quiet


def warn(message: str) -> None:
    """A non-fatal problem, on stderr so it never mixes into the report itself."""
    click.echo(f"snarl: {message}", err=True)


def _reason(exc: Exception) -> str:
    """The first line of a git error: the rest is usually advice we word ourselves."""
    lines = [line.strip() for line in str(exc).splitlines() if line.strip()]
    return lines[0] if lines else exc.__class__.__name__


class Progress:
    """One rewritten stderr line, for runs long enough that silence is unhelpful."""

    def __init__(self) -> None:
        self.width = 0

    def __call__(self, done: int, total: int) -> None:
        line = f"Analyzing {done}/{total} files…"
        print(f"\r{line}{' ' * max(0, self.width - len(line))}", end="",
              file=sys.stderr, flush=True)
        self.width = len(line)

    def clear(self) -> None:
        if self.width:
            print(f"\r{' ' * self.width}\r", end="", file=sys.stderr, flush=True)
            self.width = 0


def build_report(path: Path, *, since: str, langs: set[str] | None,
                 excludes: tuple[str, ...]) -> Report:
    """Analyze `path`. Git (file listing, churn, hotspots) is used when it is in a repo.

    A git problem degrades instead of crashing: a failed file listing falls back to walking
    the tree, and a failed history turns churn and hotspots off. Both say so on stderr.
    """
    root = gitmod.repo_root(path)

    git_files = None
    if root is not None and path.is_dir():
        try:
            git_files = gitmod.list_files(root, path)
        except gitmod.GitError as e:
            warn(f"git could not list files ({_reason(e)}); walking the tree instead")

    jobs = discover(path, excludes, langs, git_files)
    progress = Progress() if (len(jobs) >= PROGRESS_MIN_FILES
                              and sys.stderr.isatty()) else None
    try:
        results, skipped = analyze_all(jobs, progress=progress)
    finally:
        if progress is not None:
            progress.clear()
    apply_duplication(results)

    histories: dict[Path, gitmod.FileHistory] = {}
    git_on = False
    if root is not None:
        try:
            histories = gitmod.history(root, since)
        except gitmod.GitError as e:
            warn(f"no git history ({_reason(e)}); churn and hotspots are off")
        else:
            git_on = True
            if not histories:
                warn(f"no commits in the last {since!r}: churn and hotspots will be "
                     "zero (check --since)")

    abs_by_rel = {rel: Path(abs_path).resolve() for abs_path, rel, _ in jobs}
    files = []
    for res in results:
        fm = res.metrics
        if git_on:
            h = histories.get(abs_by_rel[fm.path])
            fm.churn = h.commits if h else 0
            fm.authors = h.authors if h else 0
            fm.last_modified = h.last_modified if h else None
        files.append(score_file(fm))

    score = repo_score(files)
    return Report(root=str(path), files=files, repo_score=score,
                  repo_grade=grade(score) if score is not None else None,
                  git=git_on, since=since, skipped=skipped,
                  project=project_name(path, root), path=str(path.resolve()))


def project_name(path: Path, git_root: Path | None) -> str:
    """A name for the report: the repo's folder name, plus the subfolder or file analyzed
    (`snarl/src`); outside git, the analyzed folder's own name."""
    resolved = path.resolve()
    if git_root is not None:
        git_root = git_root.resolve()
        rel = resolved.relative_to(git_root) if resolved.is_relative_to(git_root) else None
        if rel is not None:
            return git_root.name if rel == Path(".") else f"{git_root.name}/{rel.as_posix()}"
    return resolved.name or str(resolved)


@click.command(context_settings={"help_option_names": ["-h", "--help"]})
@click.argument("path", default=".", type=click.Path(exists=True, path_type=Path))
@click.option("--json", "as_json", is_flag=True, help="Output JSON instead of text.")
@click.option("--html", "as_html", is_flag=True,
              help="Write an HTML report instead of text (to the -o file, or "
                   f"{DEFAULT_HTML_OUTPUT}).")
@click.option("-o", "--output", type=click.Path(dir_okay=False, path_type=Path),
              help=f"Write to this file (default: stdout; html: {DEFAULT_HTML_OUTPUT}).")
@click.option("--since", default="1 year", show_default=True,
              help="Churn window, in any form `git log --since` accepts.")
@click.option("--lang", "lang_csv", metavar="LANGS",
              help="Only these languages, comma separated (e.g. py,ts,go).")
@click.option("--exclude", "excludes", multiple=True, metavar="GLOB",
              help="Exclude paths matching GLOB (gitignore syntax). Repeatable.")
@click.option("--view", type=click.Choice(["all", "files", "functions"]), default="all",
              show_default=True, help="Sections to show in text output.")
@click.option("--sort", type=click.Choice(SORTS), default="score", show_default=True,
              help="Ranking for files and functions.")
@click.option("--top", type=click.IntRange(min=0), default=DEFAULT_TOP, show_default=True,
              help="Rows per section (0 = all). In JSON, limits worst_functions only.")
@click.option("--flagged", "flagged_only", is_flag=True,
              help="Show only flagged functions in the function section.")
@click.option("--all-files", is_flag=True,
              help="List every file in the HTML report. By default files that score 100 "
                   "are only counted, to keep the report small.")
@click.option("--min-score", type=float, metavar="N",
              help="Exit with code 1 if any file scores below N.")
@click.option("--min-function-score", type=float, metavar="N",
              help="Exit with code 1 if any function scores below N.")
@click.version_option(__version__, prog_name="snarl")
def main(path, as_json, as_html, output, since, lang_csv, excludes, view, sort, top,
         flagged_only, all_files, min_score, min_function_score):
    """Score code health per file and per function, to show what to refactor first.

    Analyzes PATH (default: the current directory).
    """
    if as_json and as_html:
        raise click.UsageError("--json and --html cannot be used together.")
    fmt = "json" if as_json else "html" if as_html else "text"
    try:
        langs = resolve_langs(lang_csv)
    except ValueError as e:
        raise click.BadParameter(str(e), param_hint="--lang") from e

    if output is not None and not output.parent.is_dir():
        raise click.ClickException(f"directory {output.parent} does not exist")
    if fmt == "html" and output is None:
        output = Path(DEFAULT_HTML_OUTPUT)

    # Say so rather than let a flag quietly do nothing.
    if fmt == "html":
        ignored = [flag for flag, given in (("--view", view != "all"),
                                            ("--sort", sort != "score"),
                                            ("--top", top != DEFAULT_TOP),
                                            ("--flagged", flagged_only)) if given]
        if ignored:
            verb = "is" if len(ignored) == 1 else "are"
            warn(f"{', '.join(ignored)} {verb} ignored with --html")
    elif fmt == "json" and view != "all":
        warn("--view is ignored with --json")
    if all_files and fmt != "html":
        warn("--all-files only applies to --html")

    report = build_report(path, since=since, langs=langs, excludes=excludes)

    stream = sys.stdout if output is None else None
    if fmt == "text":
        rendered = text.render(report, view=view, sort=sort, top=top,
                               flagged_only=flagged_only, stream=stream or _NotATty())
    elif fmt == "json":
        rendered = json_out.render(report, sort=sort, top=top, flagged_only=flagged_only)
    else:
        rendered = html.render(report, all_files=all_files)

    if output is None:
        sys.stdout.write(rendered)
    else:
        try:
            output.write_text(rendered, encoding="utf-8")
        except OSError as e:
            raise click.ClickException(f"cannot write {output}: {e.strerror or e}") from e
        click.echo(f"Wrote {output}", err=True)

    failures = []
    if min_score is not None:
        bad = [f for f in report.files if f.score < min_score]
        if bad:
            failures.append(f"{len(bad)} file(s) score below {min_score:g}")
    if min_function_score is not None:
        bad = [fn for f in report.files for fn in f.functions if fn.score < min_function_score]
        if bad:
            failures.append(f"{len(bad)} function(s) score below {min_function_score:g}")
    if failures:
        click.echo("snarl: " + "; ".join(failures), err=True)
        sys.exit(1)


class _NotATty:
    """Stand-in stream for text written to a file: no colors, no width limit."""

    def isatty(self) -> bool:
        return False


if __name__ == "__main__":
    main()
