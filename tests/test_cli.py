import json
import shutil

from click.testing import CliRunner

from snarl.cli import main

TANGLED = "def tangled(x):\n    y = 0\n" + "\n".join(
    f"    if x == {i}:\n        y += {i}" for i in range(29)) + "\n    return y\n"


def project(tmp_path, fixtures_dir):
    shutil.copytree(fixtures_dir, tmp_path / "proj")
    (tmp_path / "proj" / "tangled.py").write_text(TANGLED)
    return tmp_path / "proj"


def test_text_output_has_both_sections(tmp_path, fixtures_dir):
    res = CliRunner().invoke(main, [str(project(tmp_path, fixtures_dir)), "--no-git"])
    assert res.exit_code == 0, res.output
    assert "Worst files" in res.output
    assert "Worst functions across all files" in res.output
    assert "tangled" in res.output


def test_views_and_flagged(tmp_path, fixtures_dir):
    root = str(project(tmp_path, fixtures_dir))
    res = CliRunner().invoke(main, [root, "--no-git", "--view", "functions", "--flagged"])
    assert "Worst files" not in res.output
    assert "Flagged functions" in res.output
    rows = [line for line in res.output.splitlines() if "tangled.py:" in line]
    assert len(rows) == 1 and "classify" not in res.output


def test_json_output(tmp_path, fixtures_dir):
    res = CliRunner().invoke(main, [str(project(tmp_path, fixtures_dir)), "--no-git",
                                    "--format", "json", "--top", "3"])
    data = json.loads(res.output)
    assert data["schema_version"] == 1
    assert data["summary"]["files"] == 13
    assert len(data["worst_functions"]) == 3
    assert data["worst_functions"][0]["name"] == "tangled"
    assert data["worst_functions"][0]["path"] == "tangled.py"


def test_html_output(tmp_path, fixtures_dir):
    out = tmp_path / "r.html"
    res = CliRunner().invoke(main, [str(project(tmp_path, fixtures_dir)), "--no-git",
                                    "--format", "html", "-o", str(out)])
    assert res.exit_code == 0
    html = out.read_text()
    assert html.startswith("<!DOCTYPE html>") and "tangled" in html and "<script" in html


def test_ci_gates(tmp_path, fixtures_dir):
    root = str(project(tmp_path, fixtures_dir))
    assert CliRunner().invoke(main, [root, "--no-git", "--min-score", "101"]).exit_code == 1
    assert CliRunner().invoke(main, [root, "--no-git", "--min-score", "10"]).exit_code == 0
    res = CliRunner().invoke(main, [root, "--no-git", "--min-function-score", "60"])
    assert res.exit_code == 1


def test_bad_language_is_usage_error(tmp_path):
    res = CliRunner().invoke(main, [str(tmp_path), "--lang", "cobol"])
    assert res.exit_code == 2


def test_git_required_but_missing(tmp_path):
    res = CliRunner().invoke(main, [str(tmp_path), "--git"])
    assert res.exit_code == 2 and "not inside a git repository" in res.output
