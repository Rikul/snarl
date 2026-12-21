import textwrap

import pytest

from conftest import FIXTURES, analyze, fn
from snarl.analyzer import analyze_source, is_generated, skip_reason

# Every fixture holds the same `classify` function: an if/else-if/else chain with a loop and
# an inner if, a 3-way switch with a default arm, and 4 exits.
#   CCN       = 1 + if + && + for + inner if + else-if + 2 non-default cases = 8
#   cognitive = if 1 + && 1 + for 2 + inner if 3 + else-if 1 + else 1 + switch 1 = 10
FIXTURE_LANGS = [
    ("sample.py", "py"), ("sample.js", "js"), ("sample.ts", "ts"), ("sample.go", "go"),
    ("Sample.java", "java"), ("sample.c", "c"), ("sample.cpp", "cpp"), ("Sample.cs", "cs"),
    ("sample.rs", "rust"), ("sample.rb", "ruby"), ("sample.php", "php"), ("sample.kt", "kotlin"),
]


@pytest.mark.parametrize("filename,lang", FIXTURE_LANGS)
def test_fixture_metrics(filename, lang):
    src = (FIXTURES / filename).read_bytes()
    m = analyze_source(src, filename, lang).metrics
    names = {f.name.split(".")[-1].lower(): f for f in m.functions}
    assert set(names) == {"classify", "simple"}
    c = names["classify"]
    assert (c.ccn, c.cognitive, c.nesting, c.params, c.exits) == (8, 10, 3, 3, 4)
    s = names["simple"]
    assert (s.ccn, s.cognitive, s.nesting, s.params) == (1, 0, 0, 0)
    assert m.import_count == 1


def py(code):
    return analyze(textwrap.dedent(code))


def test_cc_counts_ifs_and_boolean_operators():
    m = py("""
        def f(a, b):
            if a:
                pass
            if b and a:
                pass
            if b:
                pass
        """)
    assert fn(m, "f").ccn == 5


def test_boolean_sequences_for_cognitive():
    m = py("""
        def same(a, b, c):
            return a and b and c

        def mixed(a, b, c):
            return a and b or c
        """)
    assert fn(m, "same").cognitive == 1
    assert fn(m, "mixed").cognitive == 2
    assert fn(m, "same").ccn == 3


def test_else_if_chain_does_not_nest():
    m = py("""
        def f(x):
            if x == 1:
                return 1
            elif x == 2:
                return 2
            elif x == 3:
                return 3
            else:
                return 4
        """)
    f = fn(m, "f")
    assert f.nesting == 1
    assert f.cognitive == 4  # if, elif, elif, else
    assert f.ccn == 4


def test_nesting_increments_cognitive():
    m = py("""
        def f(a):
            for x in a:
                while x:
                    if x:
                        pass
        """)
    f = fn(m, "f")
    assert f.nesting == 3
    assert f.cognitive == 1 + 2 + 3


def test_nested_function_is_separate_and_excluded_from_parent_length():
    m = py("""
        def outer(x):
            def inner(y):
                if y:
                    return 1
                return 2
            return inner(x)
        """)
    outer, inner = fn(m, "outer"), fn(m, "outer.inner")
    assert inner.ccn == 2 and outer.ccn == 1
    assert inner.sloc == 4
    assert outer.sloc == 2


def test_recursion_adds_cognitive():
    m = py("""
        def fact(n):
            if n <= 1:
                return 1
            return n * fact(n - 1)
        """)
    assert fn(m, "fact").cognitive == 2


def test_same_name_on_another_receiver_is_not_recursion():
    m = py("""
        class A(B):
            def __init__(self, x):
                super().__init__(x)

            def save(self):
                self.repo.save(self)

            def walk(self, n):
                if n:
                    self.walk(n - 1)
        """)
    assert fn(m, "A.__init__").cognitive == 0
    assert fn(m, "A.save").cognitive == 0
    assert fn(m, "A.walk").cognitive == 2


@pytest.mark.parametrize("lang,code,cognitive", [
    ("java", "class A { void f(int n) { if (n > 0) this.f(n - 1); } }", 2),
    ("java", "class A extends B { void f() { super.f(); } }", 0),
    ("go", "package p\nfunc (t *T) Walk(n int) { if n > 0 { t.Walk(n - 1) } }", 2),
    ("go", "package p\nfunc (t *T) Walk() { t.child.Walk() }", 0),
])
def test_recursion_through_own_receiver(lang, code, cognitive):
    m = analyze(code, lang)
    assert m.functions[0].cognitive == cognitive


def test_condition_ops_counts_the_largest_single_condition():
    m = py("""
        def f(a, b, c, d, e):
            if a and b:
                pass
            if a and (b or not c) and d and e:
                pass
            return g(a and b, c or d)
        """)
    assert fn(m, "f").condition_ops == 4


def test_fan_out_counts_distinct_callees():
    m = py("""
        def f(self, db, x):
            self.save(x)
            db.save(x)
            db.save(x + 1)
            print(len(x))
            Path(x).resolve()
            Path(x + "/").resolve()
            items = [str(i) for i in x]
            return lambda: helper()
        """)
    # self.save, db.save, print, len, Path, Path().resolve, str, helper
    assert fn(m, "f").fan_out == 8


def test_fan_out_of_nested_function_is_its_own():
    m = py("""
        def outer():
            a()
            def inner():
                b()
                c()
            return inner
        """)
    assert fn(m, "outer").fan_out == 1
    assert fn(m, "outer.inner").fan_out == 2


@pytest.mark.parametrize("lang,code", [
    ("java", "class A { void f() { this.g(); x.g(); x.g(); h(); } }"),
    ("go", "package p\nfunc f() { g(); x.G(); x.G(); fmt.Println() }"),
    ("ruby", "def f\n  g(1)\n  x.g\n  x.g\n  h(2)\nend\n"),
])
def test_fan_out_across_languages(lang, code):
    assert analyze(code, lang).functions[0].fan_out == 3


def test_unreachable_statements_after_exits():
    m = py("""
        def f(xs):
            for x in xs:
                continue
                print(x)
            return 1
            print("never")
            cleanup()

        def ok(x):
            if x:
                return 1
            return 2
        """)
    assert fn(m, "f").unreachable == 3
    assert fn(m, "ok").unreachable == 0


@pytest.mark.parametrize("lang,code", [
    ("java", "class A { int f(int x) { if (x > 0) return 1; else g(); return 2; } }"),
    ("c", "int f(int x) { switch (x) { case 1: return 1; case 2: g(); } return 0; out: g(); }"),
    ("js", "function f() { return helper(); function helper() { return 1; } }"),
    ("ruby", "def f(x)\n  return 1\nrescue\n  g\nend\n"),
])
def test_reachable_code_after_exits_is_not_flagged(lang, code):
    m = analyze(code, lang)
    assert all(f.unreachable == 0 for f in m.functions)


def test_null_coalescing_is_not_a_compound_condition():
    m = analyze("function f(a, b, c) { return a ?? b ?? c ?? 0; }", "js")
    assert m.functions[0].condition_ops == 0


def test_self_and_cls_are_not_parameters():
    m = py("""
        class A:
            def m(self, a, b=1, *args, **kw):
                pass

            @classmethod
            def c(cls):
                pass
        """)
    assert fn(m, "A.m").params == 4
    assert fn(m, "A.c").params == 0


def test_lambdas_add_closure_depth_and_nesting():
    m = analyze(textwrap.dedent("""
        function f(items) {
          return items.map(x => items.filter(y => {
            if (y) { return x; }
          }));
        }
        const named = (a, b) => a + b;
        """), "js")
    f = fn(m, "f")
    assert f.closure_depth == 2
    assert f.nesting == 3  # the if sits inside two lambdas
    assert fn(m, "named").params == 2


def test_go_methods_get_receiver_prefix():
    m = analyze("package p\nfunc (s *Server) Run(a, b int) error { return nil }\n", "go")
    assert fn(m, "Server.Run").params == 2


def test_csharp_property_accessor_with_body_counts_auto_property_does_not():
    m = analyze(textwrap.dedent("""
        class A {
            int X { get; set; }
            int Y { get { if (z) { return 1; } return 2; } }
        }
        """), "cs")
    names = [f.name for f in m.functions]
    assert names == ["A.Y.get"]
    assert m.functions[0].ccn == 2


def test_file_level_counts():
    m = py("""
        import os
        from x import y

        # TODO: one
        # FIXME: two
        def f():
            return 1  # trailing comment
        """)
    assert m.import_count == 2
    assert m.todo_count == 2
    assert m.comment_lines == 2
    assert m.sloc == 4


def test_duplication_detected_across_files():
    from snarl.metrics.duplication import apply_duplication

    block = "\n".join(f"    total = total + values[{i}] * weight + offset" for i in range(8))
    code = f"def f(values, weight, offset):\n    total = 0\n{block}\n    return total\n"
    a = analyze_source(code.encode(), "a.py", "py")
    b = analyze_source(code.replace("def f", "def g").encode(), "b.py", "py")
    c = analyze_source(b"def h():\n    return 1\n", "c.py", "py")
    apply_duplication([a, b, c])
    assert a.metrics.duplication > 50 and b.metrics.duplication > 50
    assert c.metrics.duplication == 0


MODS = ("fs", "os", "io", "net", "sort", "time")
CLASSES = ("List", "Map", "Set", "Deque", "Queue", "Optional")
IMPORT_HEADERS = {
    "py": ("from __future__ import annotations\nfrom typing import Any\nfrom pathlib import Path\n"
           "from collections import defaultdict\nfrom dataclasses import dataclass, field\n"
           "from .models import FileMetrics\nfrom .scoring import grade\n"),
    "js": "".join(f'const {m} = require("{m}");\n' for m in MODS),
    "java": ("package com.example.app.core;\n"
             + "".join(f"import java.util.{c};\n" for c in CLASSES)
             + "class A { int x() { return 1; } }\n"),
    "go": 'package main\n\nimport (\n' + "".join(f'\t"{m}"\n' for m in MODS)
          + ")\n\nfunc main() {}\n",
}


@pytest.mark.parametrize("lang", sorted(IMPORT_HEADERS))
def test_shared_imports_are_not_duplication(lang):
    from snarl.metrics.duplication import apply_duplication

    src = IMPORT_HEADERS[lang].encode()
    a = analyze_source(src, f"a.{lang}", lang)
    b = analyze_source(src, f"b.{lang}", lang)
    apply_duplication([a, b])
    assert a.metrics.duplication == 0 and b.metrics.duplication == 0


def test_constants_with_different_values_are_not_duplication():
    from snarl.metrics.duplication import apply_duplication

    names = ("DATE", "TIME", "YEAR_MONTH", "MONTH_DAY", "SHORT_DATE", "DECIMAL", "THOUSAND")
    a, b = (analyze_source("".join(f'{n}_FORMAT = "{v}{i}"\n' for i, n in enumerate(names))
                           .encode(), f"{v}.py", "py") for v in ("x", "y"))
    apply_duplication([a, b])
    assert a.metrics.duplication == 0
    same = analyze_source("".join(f'{n}_FORMAT = "x{i}"\n' for i, n in enumerate(names))
                          .encode(), "z.py", "py")
    apply_duplication([a, same])
    assert a.metrics.duplication == 100  # identical constants still are


def test_skip_reasons():
    assert skip_reason(b"a\0b") == "binary"
    assert skip_reason(b"x" * 5000) == "minified"
    assert is_generated(b"// Code generated by protoc. DO NOT EDIT.\npackage x\n")
    assert not is_generated(b'PATTERN = "do not edit"\n')


def test_python_docstrings_count_as_comments():
    m = py('''
        def f(x):
            """Explain f.

            At length.
            """
            return x
        ''')
    assert fn(m, "f").sloc == 2
    assert m.comment_lines == 4


def test_class_metrics_group_methods_and_exclude_nested_classes():
    m = py("""
        class A:
            x = 1

            def f(self, a):
                if a:
                    pass
                def helper():
                    if a:
                        pass

            class B:
                def g(self):
                    pass

            def h(self):
                pass

        class Data:
            x: int

        def free():
            pass
        """)
    classes = {c.name: c for c in m.classes}
    assert set(classes) == {"A", "A.B"}  # Data has no methods
    a = classes["A"]
    assert (a.methods, a.wmc) == (2, 5)  # f 2 + helper 2 + h 1
    assert a.sloc == 10  # 13 code lines, minus B's 3


@pytest.mark.parametrize("lang,code,name", [
    ("go", "package p\ntype T struct{}\nfunc (t *T) A() { if x {} }\nfunc (t T) B() {}\n"
           "func free() {}\n", "T"),
    ("rust", "struct S;\nimpl S { fn a(&self) { if x {} } }\nimpl Tr for S { fn b(&self) {} }\n"
             "mod m { fn free() {} }\n", "S"),
    ("cpp", "namespace n { class C { void a() { if (x) {} } void b() {} }; void free() {} }",
     "n.C"),
])
def test_classes_across_languages(lang, code, name):
    m = analyze(code, lang)
    assert [(c.name, c.methods, c.wmc) for c in m.classes] == [(name, 2, 3)]


def test_god_class_is_flagged_on_its_file():
    methods = "\n".join(
        f"    def m{i}(self, x):\n        if x:\n            return {i}\n        return 0\n"
        for i in range(25))
    m = analyze(f"class Big:\n{methods}\n\nclass Small:\n    def f(self):\n        pass\n")
    classes = {c.name: c for c in m.classes}
    assert classes["Big"].wmc == 50 and classes["Big"].god_class
    assert not classes["Small"].god_class
    assert m.god_classes == 1
    assert m.reasons[0] == "god class Big (WMC 50, 25 methods)"


def test_fan_out_keeps_different_call_chains_and_pointers_apart():
    m = py("""
        def f():
            foo(1).bar(2).baz()
            foo(3).qux(4).baz()
        """)
    # foo, foo().bar, foo().bar().baz, foo().qux, foo().qux().baz
    assert fn(m, "f").fan_out == 5
    c = analyze("void f(void) { (*a)(1); (*b)(2); (*a)(3); }", "c")
    assert c.functions[0].fan_out == 2


@pytest.mark.parametrize("lang,code", [
    ("js", "class K { #walk(n) { if (n) this.#walk(n - 1); } }"),
    ("java", "class K { <T> void foo(int n) { if (n > 0) this.<T>foo(n - 1); } }"),
])
def test_recursion_through_private_and_generic_calls(lang, code):
    assert analyze(code, lang).functions[0].cognitive == 2


def test_anonymous_classes_do_not_merge():
    m = analyze("const A = class { a() { if (x) {} } b() {} };\n"
                "const B = class { c() { if (y) {} } };\n"
                "register(class { d() {} });\n", "js")
    assert [(c.name, c.methods) for c in m.classes] == [
        ("A", 2), ("B", 1), ("<anonymous:3>", 1)]
    assert [f.name for f in m.functions][:3] == ["A.a", "A.b", "B.c"]


def test_cpp_forward_declarations_are_not_part_of_the_class():
    m = analyze("class Foo;\n\n\n"
                "class Foo {\n  void a() { struct stat st; if (x) {} }\n};\n", "cpp")
    assert [(c.name, c.start_line, c.sloc) for c in m.classes] == [("Foo", 4, 3)]


def test_cpp_methods_defined_outside_the_class_belong_to_it():
    m = analyze("class Big { void m1(); void m2(); };\n"
                "void Big::m1() { if (x) {} }\n"
                "void Big::m2() { if (y) {} }\n"
                "template <typename T> void Box<T>::put(T v) {}\n"
                "void free_fn() {}\n", "cpp")
    assert [(c.name, c.methods, c.wmc) for c in m.classes] == [("Big", 2, 4), ("Box", 1, 1)]


def test_ruby_singleton_class_methods_stay_in_their_class():
    m = analyze("class Foo\n  class << self\n    def a; end\n    def b; end\n  end\n"
                "  def c; end\nend\n", "ruby")
    assert [(c.name, c.methods) for c in m.classes] == [("Foo", 3)]
    assert [f.name for f in m.functions] == ["Foo.a", "Foo.b", "Foo.c"]


def test_rust_generic_impls_of_one_type_merge():
    m = analyze("struct Foo<T>(T);\nimpl<T> Foo<T> { fn a(&self) { if x {} } }\n"
                "impl Foo<u8> { fn b(&self) {} }\nimpl<U: Clone> Foo<U> { fn c(&self) {} }\n",
                "rust")
    assert [(c.name, c.methods, c.wmc) for c in m.classes] == [("Foo", 3, 4)]
