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
                                    "--json", "--top", "3"])
    data = json.loads(res.output)
    assert data["schema_version"] == 1
    assert data["summary"]["files"] == 13
    assert len(data["worst_functions"]) == 3
    assert data["worst_functions"][0]["name"] == "tangled"
    assert data["worst_functions"][0]["path"] == "tangled.py"


def test_html_output(tmp_path, fixtures_dir):
    out = tmp_path / "r.html"
    res = CliRunner().invoke(main, [str(project(tmp_path, fixtures_dir)), "--no-git",
                                    "--html", "-o", str(out)])
    assert res.exit_code == 0
    html = out.read_text()
    assert html.startswith("<!DOCTYPE html>") and "tangled" in html and "<script" in html


def test_json_and_html_together_is_an_error(tmp_path, fixtures_dir):
    res = CliRunner().invoke(main, [str(project(tmp_path, fixtures_dir)), "--no-git",
                                    "--json", "--html"])
    assert res.exit_code == 2 and "cannot be used together" in res.output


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


def _three_files(tmp_path, fixtures_dir):
    root = tmp_path / "three"
    root.mkdir()
    for name in ("sample.py", "sample.go", "sample.rs"):
        shutil.copy(fixtures_dir / name, root / name)
    return str(root)


def test_hidden_rows_are_reported(tmp_path, fixtures_dir):
    res = CliRunner().invoke(main, [_three_files(tmp_path, fixtures_dir), "--no-git",
                                    "--top", "2"])
    assert "Worst 2 of 3 files" in res.output
    assert "… 1 more file (use --top 0 to show all)" in res.output
    assert "Worst 2 of 6 functions" in res.output
    assert "… 4 more functions" in res.output


def test_top_zero_shows_everything(tmp_path, fixtures_dir):
    res = CliRunner().invoke(main, [_three_files(tmp_path, fixtures_dir), "--no-git",
                                    "--top", "0"])
    assert "more file" not in res.output and "more function" not in res.output
    assert "Worst files (sorted by score)" in res.output


def test_default_shows_40_rows(tmp_path):
    root = tmp_path / "many"
    root.mkdir()
    (root / "m.py").write_text("".join(f"def f{i}(x):\n    return x\n\n" for i in range(45)))
    res = CliRunner().invoke(main, [str(root), "--no-git", "--view", "functions"])
    rows = [line for line in res.output.splitlines() if "m.py:" in line]
    assert len(rows) == 40
    assert "Worst 40 of 45 functions" in res.output and "… 5 more functions" in res.output


def test_json_reports_total_functions(tmp_path, fixtures_dir):
    res = CliRunner().invoke(main, [str(project(tmp_path, fixtures_dir)), "--no-git",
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
    res = CliRunner().invoke(main, [root, "--no-git"])
    assert "1 god class" in res.output and "God classes (sorted by WMC)" in res.output
    data = json.loads(CliRunner().invoke(main, [root, "--no-git", "--json"]).output)
    assert data["summary"]["god_classes"] == 1
    assert [(c["name"], c["path"], c["wmc"]) for c in data["god_classes"]] == [
        ("Big", "big.py", 50)]
    html = tmp_path / "r.html"
    CliRunner().invoke(main, [root, "--no-git", "--html", "-o", str(html)])
    assert 'data-tab="classes"' in html.read_text()


def test_no_god_class_section_when_there_are_none(tmp_path, fixtures_dir):
    res = CliRunner().invoke(main, [str(project(tmp_path, fixtures_dir)), "--no-git"])
    assert "God classes" not in res.output and "god class" not in res.output
