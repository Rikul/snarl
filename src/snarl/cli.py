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


def build_report(path: Path, *, use_git: bool | None, since: str, diff_ref: str | None,
                 langs: set[str] | None, excludes: tuple[str, ...]) -> Report:
    root = gitmod.repo_root(path) if use_git is not False else None
    if use_git and root is None:
        raise click.UsageError(f"--git given but {path} is not inside a git repository")
    if diff_ref and root is None:
        raise click.UsageError("--diff needs a git repository")
    git_on = root is not None

    git_files = None
    if git_on and path.is_dir():
        git_files = gitmod.list_files(root, path)
    jobs = discover(path, excludes, langs, git_files)

    if diff_ref:
        try:
            changed = gitmod.changed_files(root, diff_ref)
        except gitmod.GitError as e:
            raise click.UsageError(f"--diff {diff_ref}: {e}") from e
        jobs = [j for j in jobs if Path(j[0]).resolve() in changed]

    results, skipped = analyze_all(jobs)
    apply_duplication(results)

    histories = gitmod.history(root, since) if git_on else {}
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
    return Report(root=str(path), files=files, repo_score=score, repo_grade=grade(score),
                  git=git_on, since=since, diff_ref=diff_ref, skipped=skipped,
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
@click.option("--git/--no-git", "use_git", default=None,
              help="Use git for file listing, churn and hotspots (default: auto-detect).")
@click.option("--since", default="6 months", show_default=True,
              help="Churn window, in any form `git log --since` accepts.")
@click.option("--diff", "diff_ref", metavar="REF",
              help="Only analyze files changed relative to REF (e.g. main).")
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
@click.option("--min-score", type=float, metavar="N",
              help="Exit with code 1 if any file scores below N.")
@click.option("--min-function-score", type=float, metavar="N",
              help="Exit with code 1 if any function scores below N.")
@click.version_option(__version__, prog_name="snarl")
def main(path, as_json, as_html, output, use_git, since, diff_ref, lang_csv, excludes, view,
         sort, top, flagged_only, min_score, min_function_score):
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

    report = build_report(path, use_git=use_git, since=since, diff_ref=diff_ref,
                          langs=langs, excludes=excludes)

    if fmt == "html" and output is None:
        output = Path(DEFAULT_HTML_OUTPUT)
    stream = sys.stdout if output is None else None
    if fmt == "text":
        rendered = text.render(report, view=view, sort=sort, top=top,
                               flagged_only=flagged_only, stream=stream or _NotATty())
    elif fmt == "json":
        rendered = json_out.render(report, sort=sort, top=top, flagged_only=flagged_only)
    else:
        rendered = html.render(report)

    if output is None:
        sys.stdout.write(rendered)
    else:
        output.write_text(rendered, encoding="utf-8")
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
