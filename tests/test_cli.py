import json
import shutil
from pathlib import Path

from click.testing import CliRunner

from conftest import stderr
from snarl.cli import main

TANGLED = "def tangled(x):\n    y = 0\n" + "\n".join(
    f"    if x == {i}:\n        y += {i}" for i in range(29)) + "\n    return y\n"


def project(tmp_path, fixtures_dir):
    shutil.copytree(fixtures_dir, tmp_path / "proj")
    (tmp_path / "proj" / "tangled.py").write_text(TANGLED)
    return tmp_path / "proj"


def test_text_output_has_both_sections(tmp_path, fixtures_dir):
    res = CliRunner().invoke(main, [str(project(tmp_path, fixtures_dir))])
    assert res.exit_code == 0, res.output
    assert "Worst files" in res.output
    assert "Worst functions across all files" in res.output
    assert "tangled" in res.output


def test_views_and_flagged(tmp_path, fixtures_dir):
    root = str(project(tmp_path, fixtures_dir))
    res = CliRunner().invoke(main, [root, "--view", "functions", "--flagged"])
    assert "Worst files" not in res.output
    assert "Flagged functions" in res.output
    rows = [line for line in res.output.splitlines() if "tangled.py:" in line]
    assert len(rows) == 1 and "classify" not in res.output


def test_json_output(tmp_path, fixtures_dir):
    res = CliRunner().invoke(main, [str(project(tmp_path, fixtures_dir)),
                                    "--json", "--top", "3"])
    data = json.loads(res.output)
    assert data["schema_version"] == 2
    assert data["summary"]["files"] == 13
    assert len(data["worst_functions"]) == 3
    assert data["worst_functions"][0]["name"] == "tangled"
    assert data["worst_functions"][0]["path"] == "tangled.py"


def test_html_output(tmp_path, fixtures_dir):
    out = tmp_path / "r.html"
    res = CliRunner().invoke(main, [str(project(tmp_path, fixtures_dir)),
                                    "--html", "-o", str(out)])
    assert res.exit_code == 0
    html = out.read_text()
    assert html.startswith("<!DOCTYPE html>") and "tangled" in html and "<script" in html


def html_data(root, out, *flags):
    res = CliRunner().invoke(main, [root, "--html", "-o", str(out), *flags])
    assert res.exit_code == 0, res.output
    payload = out.read_text().split('<script id="data" type="application/json">')[1]
    return json.loads(payload.split("</script>")[0])


def test_html_lists_files_that_score_100_only_on_request(tmp_path, fixtures_dir):
    root = project(tmp_path, fixtures_dir)
    (root / "perfect.py").write_text("def f():\n    return 1\n")
    # Scores 100 too, but unreachable code is flagged: it must stay listed.
    (root / "dead.py").write_text("def f():\n    return 1\n    print(2)\n")
    data = html_data(str(root), tmp_path / "r.html")
    full = html_data(str(root), tmp_path / "full.html", "--all-files")

    listed = {f["path"]: f for f in data["files"]}
    every = {f["path"]: f for f in full["files"]}
    # Nor in the table shown without JavaScript.
    assert "perfect.py" not in (tmp_path / "r.html").read_text()
    assert "perfect.py" not in listed and every["perfect.py"]["score"] == 100
    assert every["dead.py"]["score"] == 100 and "dead.py" in listed
    assert all(f["score"] == 100 for p, f in every.items() if p not in listed)
    assert all(every[p] == f for p, f in listed.items())  # all functions of a listed file
    # Totals still count every file, so the page can say how many it left out.
    assert data["summary"]["files"] == full["summary"]["files"] == len(every)
    fn = dict(zip(data["function_fields"], listed["tangled.py"]["functions"][0], strict=True))
    assert fn["name"] == "tangled" and fn["flagged"]


def test_all_files_warns_without_html(tmp_path, fixtures_dir):
    root = str(project(tmp_path, fixtures_dir))
    res = CliRunner().invoke(main, [root, "--all-files"])
    assert "--all-files only applies to --html" in stderr(res)


def test_json_and_html_together_is_an_error(tmp_path, fixtures_dir):
    res = CliRunner().invoke(main, [str(project(tmp_path, fixtures_dir)),
                                    "--json", "--html"])
    assert res.exit_code == 2 and "cannot be used together" in res.output


def test_ci_gates(tmp_path, fixtures_dir):
    root = str(project(tmp_path, fixtures_dir))
    assert CliRunner().invoke(main, [root, "--min-score", "101"]).exit_code == 1
    assert CliRunner().invoke(main, [root, "--min-score", "10"]).exit_code == 0
    res = CliRunner().invoke(main, [root, "--min-function-score", "60"])
    assert res.exit_code == 1


def test_bad_language_is_usage_error(tmp_path):
    res = CliRunner().invoke(main, [str(tmp_path), "--lang", "cobol"])
    assert res.exit_code == 2


def _three_files(tmp_path, fixtures_dir):
    root = tmp_path / "three"
    root.mkdir()
    for name in ("sample.py", "sample.go", "sample.rs"):
        shutil.copy(fixtures_dir / name, root / name)
    return str(root)


def test_hidden_rows_are_reported(tmp_path, fixtures_dir):
    res = CliRunner().invoke(main, [_three_files(tmp_path, fixtures_dir),
                                    "--top", "2"])
    assert "Worst 2 of 3 files" in res.output
    assert "… 1 more file (use --top 0 to show all)" in res.output
    assert "Worst 2 of 6 functions" in res.output
    assert "… 4 more functions" in res.output


def test_top_zero_shows_everything(tmp_path, fixtures_dir):
    res = CliRunner().invoke(main, [_three_files(tmp_path, fixtures_dir),
                                    "--top", "0"])
    assert "more file" not in res.output and "more function" not in res.output
    assert "Worst files (sorted by score)" in res.output


def test_default_shows_40_rows(tmp_path):
    root = tmp_path / "many"
    root.mkdir()
    (root / "m.py").write_text("".join(f"def f{i}(x):\n    return x\n\n" for i in range(45)))
    res = CliRunner().invoke(main, [str(root), "--view", "functions"])
    rows = [line for line in res.output.splitlines() if "m.py:" in line]
    assert len(rows) == 40
    assert "Worst 40 of 45 functions" in res.output and "… 5 more functions" in res.output


def test_json_reports_total_functions(tmp_path, fixtures_dir):
    res = CliRunner().invoke(main, [str(project(tmp_path, fixtures_dir)),
                                    "--json", "--top", "3"])
    data = json.loads(res.output)
    assert len(data["worst_functions"]) == 3
    assert data["worst_functions_total"] == 25


def test_god_classes_in_text_json_and_html(tmp_path):
    methods = "\n".join(
        f"    def m{i}(self, x):\n        if x:\n            return {i}\n        return 0\n"
        for i in range(25))
    (tmp_path / "big.py").write_text(f"class Big:\n{methods}")
    root = str(tmp_path)
    res = CliRunner().invoke(main, [root])
    assert "1 god class" in res.output and "God classes (sorted by WMC)" in res.output
    data = json.loads(CliRunner().invoke(main, [root, "--json"]).output)
    assert data["summary"]["god_classes"] == 1
    assert [(c["name"], c["path"], c["wmc"]) for c in data["god_classes"]] == [
        ("Big", "big.py", 50)]
    html = tmp_path / "r.html"
    CliRunner().invoke(main, [root, "--html", "-o", str(html)])
    assert 'data-tab="classes"' in html.read_text()


def test_no_god_class_section_when_there_are_none(tmp_path, fixtures_dir):
    res = CliRunner().invoke(main, [str(project(tmp_path, fixtures_dir))])
    assert "God classes" not in res.output and "god class" not in res.output


def test_output_directory_that_does_not_exist_is_a_clean_error(tmp_path, fixtures_dir):
    """Not a traceback: -o is checked before the (possibly slow) analysis runs."""
    out = tmp_path / "nope" / "r.html"
    res = CliRunner().invoke(main, [str(project(tmp_path, fixtures_dir)), "--html",
                                    "-o", str(out)])
    assert res.exit_code == 1
    assert "does not exist" in res.output
    assert "Traceback" not in res.output


def test_empty_language_list_is_a_usage_error(tmp_path, fixtures_dir):
    """`--lang ",,"` names no language: it must not quietly analyze everything."""
    root = str(project(tmp_path, fixtures_dir))
    for value in ("", ",,", " , "):
        res = CliRunner().invoke(main, [root, "--lang", value])
        assert res.exit_code == 2, res.output
        assert "no language named" in res.output
    assert CliRunner().invoke(main, [root, "--lang", "py"]).exit_code == 0


def test_summary_counts_are_pluralised(tmp_path):
    root = tmp_path / "one"
    root.mkdir()
    (root / "only.py").write_text("def only():\n    return 1\n")
    out = CliRunner().invoke(main, [str(root)]).output
    assert "1 file" in out and "1 files" not in out
    assert "1 function" in out and "1 functions" not in out


def test_empty_analysis_has_no_score(tmp_path):
    """An empty directory is not an A: there is nothing to grade."""
    res = CliRunner().invoke(main, [str(tmp_path)])
    assert res.exit_code == 0
    assert "code health —" in res.output and "no files analyzed" in res.output
    assert "A 100" not in res.output

    data = json.loads(CliRunner().invoke(main, [str(tmp_path), "--json"]).output)
    assert data["summary"]["files"] == 0
    assert data["schema_version"] == 2  # the version that made score/grade nullable
    assert data["summary"]["score"] is None and data["summary"]["grade"] is None

    html = tmp_path / "empty.html"
    CliRunner().invoke(main, [str(tmp_path), "--html", "-o", str(html)])
    body = html.read_text()
    assert "None" not in body.split("<script")[0]  # the cards never print a Python None


def test_text_only_flags_warn_with_other_formats(tmp_path, fixtures_dir):
    root = str(project(tmp_path, fixtures_dir))
    res = CliRunner().invoke(main, [root, "--html", "-o", str(tmp_path / "r.html"),
                                    "--top", "5", "--view", "files"])
    assert "--view, --top are ignored with --html" in stderr(res)

    res = CliRunner().invoke(main, [root, "--json", "--view", "files"])
    assert "--view is ignored with --json" in stderr(res)

    # --top does limit the JSON, so it is not ignored there.
    res = CliRunner().invoke(main, [root, "--json", "--top", "3"])
    assert "ignored" not in stderr(res)
    assert CliRunner().invoke(main, [root]).exit_code == 0  # text output warns about nothing


def test_git_failure_degrades_with_a_warning(tmp_path, fixtures_dir, monkeypatch):
    """A broken repository must not take the analysis down with it."""
    from snarl import git as gitmod

    root = project(tmp_path, fixtures_dir)

    def boom(*args, **kwargs):
        raise gitmod.GitError("fatal: boom")

    monkeypatch.setattr(gitmod, "repo_root", lambda path: Path(root))
    monkeypatch.setattr(gitmod, "list_files", boom)
    monkeypatch.setattr(gitmod, "history", boom)

    res = CliRunner().invoke(main, [str(root)])
    assert res.exit_code == 0, res.output
    assert "walking the tree instead" in stderr(res)
    assert "no git history" in stderr(res)
    assert "Worst files" in res.output and "CHURN" not in res.output
