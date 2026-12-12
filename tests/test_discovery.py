from pathlib import Path

import pytest

from snarl.discovery import discover
from snarl.languages.registry import resolve_langs


def make(tmp_path: Path, files: dict[str, str]) -> Path:
    for rel, body in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)
    return tmp_path


def rels(jobs):
    return [rel for _, rel, _ in jobs]


def test_walk_with_builtin_excludes_and_gitignore(tmp_path):
    root = make(tmp_path, {
        "a.py": "", "src/b.ts": "", "src/c.tsx": "", "README.md": "",
        "node_modules/x/index.js": "", "dist/out.js": "", "lib/app.min.js": "",
        "secret/s.go": "", ".gitignore": "secret/\n",
    })
    assert rels(discover(root)) == ["a.py", "src/b.ts", "src/c.tsx"]


def test_user_excludes_and_lang_filter(tmp_path):
    root = make(tmp_path, {"a.py": "", "tests/t.py": "", "m.go": "", "x.ts": "", "y.tsx": ""})
    assert rels(discover(root, excludes=("tests/",))) == ["a.py", "m.go", "x.ts", "y.tsx"]
    assert rels(discover(root, langs=resolve_langs("go,ts"))) == ["m.go", "x.ts", "y.tsx"]


def test_single_file(tmp_path):
    root = make(tmp_path, {"a.rb": ""})
    assert discover(root / "a.rb") == [(str((root / "a.rb").resolve()), "a.rb", "ruby")]


def test_unknown_language():
    with pytest.raises(ValueError):
        resolve_langs("py,cobol")
