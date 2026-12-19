import textwrap

from conftest import analyze, fn
from snarl.models import ClassMetrics, FileMetrics, FunctionMetrics
from snarl.scoring import (
    flagged_share,
    grade,
    is_test_path,
    penalty,
    repo_score,
    score_class,
    score_file,
    score_function,
)


def test_penalty_curve():
    assert penalty(5, 10, 20) == 0
    assert penalty(10, 10, 20) == 0
    assert penalty(15, 10, 20) == 0.5
    assert penalty(20, 10, 20) == 1
    assert penalty(99, 10, 20) == 1


def test_grades():
    assert [grade(s) for s in (100, 90, 89.9, 75, 60, 40, 39.9)] == list("AABBCDF")


def test_trivial_function_scores_100():
    f = score_function(FunctionMetrics("f", 1, 2, sloc=2))
    assert f.score == 100 and f.grade == "A" and not f.flagged and f.reasons == []


def test_monster_function_is_f():
    f = score_function(FunctionMetrics("f", 1, 150, sloc=150, ccn=30, cognitive=60, nesting=7))
    assert f.score < 40 and f.grade == "F" and f.flagged
    assert f.reasons[0].startswith("cognitive")


def test_unreachable_code_flags_without_lowering_score():
    f = score_function(FunctionMetrics("f", 1, 10, sloc=10, unreachable=2))
    assert f.score == 100 and f.flagged
    assert f.reasons == ["unreachable statements 2"]


def test_function_reaching_a_bad_threshold_is_flagged_even_if_score_ok():
    f = score_function(FunctionMetrics("f", 1, 10, sloc=10, params=9))
    assert f.score >= 60
    assert f.flagged


def test_file_score_is_monotonic_in_function_quality():
    def file_with(ccn):
        fm = FileMetrics("x", "py", sloc=40, functions=[
            FunctionMetrics("a", 1, 20, sloc=20), FunctionMetrics("b", 21, 40, sloc=20, ccn=ccn),
        ])
        return score_file(fm).score

    scores = [file_with(c) for c in (1, 12, 18, 25, 40)]
    assert scores == sorted(scores, reverse=True)


def test_bad_function_flagged_in_a_good_file():
    clean = "\n".join(
        f"def ok{i}(x):\n    y = x + {i}\n    z = y * 2\n    return z\n" for i in range(20)
    )
    ifs = "\n".join(f"    if x == {i}:\n        y += {i}" for i in range(29))
    bad = f"def tangled(x):\n    y = 0\n{ifs}\n    return y\n"
    m = analyze(clean + "\n" + bad)
    t = fn(m, "tangled")
    assert t.ccn == 30
    assert t.flagged and t.score < 60
    assert m.grade in ("A", "B")
    assert m.flagged_functions == 1


def test_file_without_functions_uses_file_level_only():
    m = analyze(textwrap.dedent("""
        X = 1
        Y = 2
        """))
    assert m.functions == [] and m.score == 100


def test_duplication_is_not_penalized_without_functions():
    data = FileMetrics("prompts.py", "py", sloc=40, duplication=80.0)
    assert score_file(data).score == 100 and data.reasons == []
    code = FileMetrics("x.py", "py", sloc=40, duplication=80.0,
                       functions=[FunctionMetrics("f", 1, 40, sloc=40)])
    assert score_file(code).score < 100
    assert any(r.startswith("duplication %") for r in code.reasons)


def test_god_class_needs_both_complexity_and_size():
    assert score_class(ClassMetrics("A", 1, 900, sloc=900, methods=10, wmc=60)).god_class
    assert score_class(ClassMetrics("A", 1, 300, sloc=300, methods=25, wmc=60)).god_class
    # Big but simple (e.g. many small accessors), or complex but compact: not god classes.
    assert not score_class(ClassMetrics("A", 1, 900, sloc=900, methods=40, wmc=45)).god_class
    assert not score_class(ClassMetrics("A", 1, 300, sloc=300, methods=10, wmc=80)).god_class


def _scored(path, *fns, sloc=None):
    fns = list(fns)
    return score_file(FileMetrics(path, "py", sloc=sloc or sum(f.sloc for f in fns) or 50,
                                  functions=fns))


def _clean(n=20):
    return FunctionMetrics("ok", 1, n, sloc=n)


def _tangled(n=150):
    return FunctionMetrics("bad", 1, n, sloc=n, ccn=30, cognitive=60, nesting=7)


def test_repo_score_leaves_out_tests_and_files_without_functions():
    src = _scored("pkg/core.py", _clean())
    assert repo_score([src]) == src.score == 100
    # A messy test file and a big data file change nothing.
    assert repo_score([src, _scored("tests/test_core.py", _tangled()),
                       _scored("pkg/settings.py", sloc=3000)]) == 100


def test_repo_score_is_discounted_by_flagged_code():
    files = [_scored("a.py", *[_clean(30) for _ in range(5)]), _scored("b.py", _tangled(150))]
    avg = (files[0].score + files[1].score) / 2
    assert flagged_share(files) == 0.5
    assert repo_score(files) == round(avg * 0.75, 1)


def test_repo_score_falls_back_when_only_tests_or_data():
    only_tests = [_scored("tests/test_a.py", _clean())]
    assert repo_score(only_tests) == 100
    assert repo_score([_scored("consts.py", sloc=10)]) is not None
    assert repo_score([]) is None


def test_is_test_path():
    for p in ["tests/x.py", "a/test/b.go", "test_x.py", "pkg/x_test.go", "src/a.spec.ts",
              "web/a.test.jsx", "src/FooTest.java", "app/__tests__/a.js", "FooTests.cs"]:
        assert is_test_path(p), p
    for p in ["src/contest.py", "latest.py", "testify/x.py", "src/attest_x.py", "Test.java"]:
        assert not is_test_path(p), p
