import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from conftest import stderr
from snarl import git
from snarl.cli import main

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def run(cwd, *args, author="A", date=None):
    env = {**os.environ, "GIT_AUTHOR_NAME": author, "GIT_AUTHOR_EMAIL": f"{author}@example.com",
           "GIT_COMMITTER_NAME": author, "GIT_COMMITTER_EMAIL": f"{author}@example.com"}
    if date:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=env)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    run(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a.py").write_text("x = 1\n")
    (tmp_path / "b.py").write_text("y = 1\n")
    (tmp_path / ".gitignore").write_text("ignored.py\n")
    run(tmp_path, "add", ".")
    run(tmp_path, "commit", "-q", "-m", "one", author="alice")
    for i in range(3):
        (tmp_path / "a.py").write_text(f"x = {i + 2}\n")
        run(tmp_path, "commit", "-q", "-am", f"edit {i}", author="bob" if i else "alice")
    return tmp_path


def test_repo_root_and_listing(repo):
    (repo / "new.py").write_text("")
    (repo / "ignored.py").write_text("")
    assert git.repo_root(repo) == repo.resolve()
    names = sorted(p.name for p in git.list_files(repo, repo))
    assert names == [".gitignore", "a.py", "b.py", "new.py"]


def test_not_a_repo(tmp_path):
    assert git.repo_root(tmp_path) is None


def test_history_churn_and_authors(repo):
    h = git.history(repo, "1 year")
    a, b = h[(repo / "a.py").resolve()], h[(repo / "b.py").resolve()]
    assert (a.commits, a.authors) == (4, 2)
    assert (b.commits, b.authors) == (1, 1)


def test_cli_with_relative_path_uses_git(repo, monkeypatch):
    monkeypatch.chdir(repo.parent)
    res = CliRunner().invoke(main, [repo.name, "--json", "--since", "1 year"])
    data = json.loads(res.output)
    assert data["summary"]["git"] is True
    churn = {f["path"]: f["churn"] for f in data["files"]}
    assert churn == {"a.py": 4, "b.py": 1}


def test_project_name_is_repo_name_plus_subfolder(repo):
    from snarl.cli import project_name

    (repo / "pkg").mkdir()
    root = git.repo_root(repo)
    assert project_name(repo, root) == repo.name
    assert project_name(repo / "pkg", root) == f"{repo.name}/pkg"
    assert project_name(repo / "a.py", root) == f"{repo.name}/a.py"
    assert project_name(repo / "pkg", None) == "pkg"


def test_report_titles_name_the_project(repo):
    from click.testing import CliRunner

    from snarl.cli import main

    out = repo / "r.html"
    CliRunner().invoke(main, [str(repo), "--html", "-o", str(out)])
    html = out.read_text()
    assert f"<title>{repo.name} code health</title>" in html
    assert f"<h1>{repo.name} code health" in html
    res = CliRunner().invoke(main, [str(repo)])
    assert res.output.startswith(f"{repo.name} code health ")


def test_repo_without_commits_does_not_crash(tmp_path):
    """An unborn branch has no history, and `git log` fails on it."""
    run(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a.py").write_text("x = 1\n")
    res = CliRunner().invoke(main, [str(tmp_path)])
    assert res.exit_code == 0, res.output
    assert "a.py" in res.output  # the file is still analyzed
    assert "no git history" in stderr(res)
    assert "CHURN" not in res.output  # no history: a churn column would be all zeros


def test_typo_in_since_warns_that_the_window_is_empty(tmp_path):
    """git reads any word it does not know as "now", so a typo gives an all-zero report."""
    run(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a.py").write_text("x = 1\n")
    run(tmp_path, "add", ".")
    run(tmp_path, "commit", "-q", "-m", "old", date="2001-01-01T00:00:00")

    res = CliRunner().invoke(main, [str(tmp_path), "--since", "banana"])
    assert res.exit_code == 0, res.output
    assert "no commits in the last 'banana'" in stderr(res)
    assert "check --since" in stderr(res)
    assert "CHURN" in res.output  # git is on: the numbers are just all zero

    # A window that does contain the commit says nothing, and counts it.
    res = CliRunner().invoke(main, [str(tmp_path), "--since", "30 years"])
    assert "no commits" not in stderr(res)
    data = json.loads(CliRunner().invoke(main, [str(tmp_path), "--since", "30 years",
                                                "--json"]).output)
    assert [(f["path"], f["churn"]) for f in data["files"]] == [("a.py", 1)]
