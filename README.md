# snarl

[![CI](https://github.com/Rikul/snarl/actions/workflows/ci.yml/badge.svg)](https://github.com/Rikul/snarl/actions/workflows/ci.yml)

Find the tangles: code health scores per file and per function.

`snarl` is a command-line tool that gives every **file** and every **function** in a codebase a
0–100 health score and an A–F grade, so you can see what to refactor first. Scores come
from cyclomatic complexity (CCN), cognitive complexity, nesting depth, function length,
parameter count, exit points, file size and duplication. With git, it also uses churn and
hotspots.

Bad functions are never hidden by a good file score. The functions are ranked across the
whole repository separately from the files, so a 300-line tangle inside an otherwise clean
file still shows up.

## Install

Install `snarl` as a command with [uv](https://docs.astral.sh/uv/). It gets its own isolated
environment and works from any directory. Straight from GitHub:

```bash
uv tool install git+https://github.com/Rikul/snarl
```

Or from a clone, editable, so code changes take effect without reinstalling:

```bash
uv tool install -e .
```

Both put `snarl` in `~/.local/bin`. If your shell can't find it afterwards, run this once
and open a new terminal:

```bash
uv tool update-shell
```

Upgrade with `uv tool upgrade snarl` and remove with `uv tool uninstall snarl`. Without uv,
[pipx](https://pipx.pypa.io/) does the same: `pipx install git+https://github.com/Rikul/snarl`,
or `pipx install -e .` from a clone.

Plain `pip install` into the system Python is refused on Ubuntu and other distributions
that mark it as externally managed, and inside a virtualenv `snarl` is only on PATH while
that environment is active.

Requires Python 3.11+. The first time a language is analyzed, `tree-sitter-language-pack`
downloads that grammar into `~/.cache/tree-sitter-language-pack`. Later runs work offline.

### For development

To run the tests and the linter, use a virtualenv in the clone:

```bash
uv venv && uv pip install -e ".[dev]"
```

```bash
source .venv/bin/activate
```

Or with plain Python:

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
```

`snarl` is on PATH only while the virtualenv is active.

## Usage

```bash
# Current directory, text output
snarl
snarl path/to/project

# HTML report (writes snarl-report.html) or JSON
snarl src --format html
snarl --format json -o health.json

# Only the flagged functions, ranked across the whole repo
snarl --view functions --flagged

# Rank by hotspot (churn x unhealthiness)
snarl --sort hotspot --since "3 months"

# Only files changed vs main, e.g. in code review
snarl --diff main

# Filter languages and paths
snarl --lang py,ts --exclude "tests/" --exclude "*_generated.go"

# CI gate: exit code 1 on failure
snarl --min-score 60 --min-function-score 40
```

| Option | Meaning |
|---|---|
| `PATH` | Directory or single file to analyze (default `.`) |
| `--format text\|json\|html` | Output format (default `text`) |
| `-o, --output FILE` | Write to a file (html defaults to `snarl-report.html`) |
| `--git / --no-git` | Use git for file listing, churn and hotspots. Default: on when PATH is inside a repo |
| `--since` | Churn window, anything `git log --since` accepts (default `6 months`) |
| `--diff REF` | Only analyze files changed relative to REF, plus untracked files |
| `--lang` | Comma-separated languages: `py js ts go java c cpp cs rust ruby php kotlin` |
| `--exclude GLOB` | Extra gitignore-style excludes (repeatable) |
| `--view all\|files\|functions` | Which sections the text output shows |
| `--sort score\|hotspot\|ccn\|loc` | Ranking used by both sections |
| `--top N` | Rows per section (default 40, 0 = all). Text output says how many rows were left out. In JSON it limits `worst_functions` only; `worst_functions_total` gives the full count |
| `--flagged` | Show only flagged functions in the function section |
| `--min-score N` | Exit 1 if any file scores below N |
| `--min-function-score N` | Exit 1 if any function scores below N |

Files are analyzed in parallel, one worker per CPU. Git repositories are listed with
`git ls-files`, so every `.gitignore` applies. Outside git, the tree is walked and
`./.gitignore` is applied. Some paths are always skipped: `node_modules`, `vendor`,
`dist`, `build`, `target`, virtualenvs, `*.min.js` and the like. Binary, minified,
generated (a `Code generated … DO NOT EDIT` style header) and very large files are
skipped and counted in the summary.

### Output

- **Text**: a summary line, then the *worst files* (grade, ⚠ flagged-function count, SLOC,
  functions, max CCN, duplication %, and churn and hotspot with git), then the *worst
  functions across all files* with `path:line`, then any *god classes*. Grades are colored on a terminal; set
  `NO_COLOR` to turn that off.
- **JSON** (`schema_version: 1`): `summary` (with `project`, the repo's name plus the
  subfolder analyzed, and the absolute `path`), every file with its metrics, reasons,
  functions and classes, the repo-wide `worst_functions` ranking, and `god_classes`.
- **HTML**: a single self-contained page (no network). It has:
  - summary cards and the grade distribution
  - column headers with a tooltip explaining each metric and its thresholds
  - a **Files** tab: the directory tree, folders first, each with totals for the files inside
    it (grade from their SLOC-weighted score). Folders start collapsed: click one to open
    it, or use *Expand all* / *Collapse all*. Click a file to list its functions. Files within
    a folder are sorted by grade, worst first, or by the column clicked. A file's function count links to
    its functions in the Functions tab
  - a **Functions** tab: every function in the repo, with a "flagged only" toggle. Each
    location links back to its file in the Files tab
  - a **Classes** tab: every class with its WMC, methods and SLOC; "flagged only" shows the
    god classes. Locations link to the Files tab too
  - a **Hotspots** tab, with git: churn against health, where bottom right is where to
    refactor first. Hover a dot for its file; click it to open the file in the Files tab

## Metrics

Per function:

| Metric | Definition |
|---|---|
| CCN | Cyclomatic complexity: 1 + each `if`/`else if`/loop/`catch`/ternary + each `&&`, `\|\|`, `and`, `or`, `??` + each non-default `case` arm |
| Cognitive | SonarSource-style. +1 per control structure, plus the current nesting level for `if`, loops, `catch`, ternaries and `switch`. `else if` and `else` are +1 with no nesting penalty. +1 per run of identical boolean operators (`a && b && c` = 1, `a && b \|\| c` = 2). +1 for recursion: a call to the function's own name, bare or through `self`/`this`/its class (`super().f()` and `other.f()` are not recursion) |
| Nesting | Deepest level of nested control structures (an `else if` chain does not deepen it) |
| Length | Source lines of code: no blank lines, comments or docstrings, and nested named functions are excluded |
| Params | Parameter count (`self`, `cls` and Rust `self` excluded) |
| Exits | `return`, `throw` and `raise` statements |
| Closure depth | Depth of nested anonymous functions (lambdas, arrow functions, blocks) |
| Condition ops | Most boolean operators (`&&`, `\|\|`, `and`, `or`) in any one condition: `a and (b or not c)` = 2. Flags compound conditions |
| Fan-out | Distinct functions called, by name as written: `self.save` and `db.save` are two, repeated calls count once. Builtins and constructors count |
| Unreachable | Statements after a `return`, `throw`/`raise`, `break` or `continue` in the same block. Statements after a goto label, case label or Ruby `rescue`/`ensure` are reachable, and function declarations (hoisted in JS) are not counted |

Named nested functions are scored on their own (`outer.inner`). Anonymous functions are
counted as part of the enclosing function and add a nesting level. When they are not
inside any function (e.g. `const f = () => …`), they are scored on their own.

Per class: methods, SLOC (nested classes excluded) and **WMC**, the CCN summed over its
methods and the functions nested in them. Go methods are grouped by receiver type, and Rust
`impl` blocks and reopened Ruby classes of one type are merged. Namespaces and Rust `mod`s
are not classes, and classes without methods (data classes, interfaces) are left out.

Per file: SLOC, function count, comment lines, TODO/FIXME/HACK/XXX count, import count and
duplication %. Duplication counts lines that belong to a run of 6 or more consecutive
significant lines (3 or more tokens each) that also appears elsewhere in this file or
another one. Comments and whitespace are ignored, and string and number literals are
normalized. With git, each file also gets commits and distinct authors within `--since`,
plus a **hotspot** score of `churn × (100 − score)`.

## Scoring

Each metric has an `(ok, bad)` pair. Its penalty is 0 at or below `ok`, rises linearly to
1 at `bad`, and stays at 1 beyond it. A score is `100 − 100 × Σ weight × penalty`.

| Function metric | ok | bad | weight |
|---|---|---|---|
| Cognitive | 15 | 40 | 0.25 |
| CCN | 10 | 25 | 0.20 |
| Length (SLOC) | 30 | 100 | 0.15 |
| Nesting | 3 | 6 | 0.15 |
| Params | 4 | 8 | 0.10 |
| Exits | 4 | 10 | 0.05 |
| Boolean operators in one condition | 3 | 6 | 0.05 |
| Fan-out | 12 | 25 | 0.05 |

| File metric | ok | bad | weight |
|---|---|---|---|
| File SLOC | 400 | 1500 | 0.40 |
| Duplication % | 5 | 25 | 0.30 |
| Function count | 30 | 80 | 0.20 |
| TODOs per 100 SLOC | 1 | 5 | 0.10 |

A **file score** is made of three parts:
- 70%: the SLOC-weighted average of its function scores
- 15%: its worst function's score
- 15%: the file-level score

A file with no functions uses only the file-level score, without the duplication penalty:
such files are data (prompts, constants, fixtures), and their duplication % is still
reported but not scored. The **repo score** is the SLOC-weighted average of the file
scores.

**Grades**: A ≥ 90, B ≥ 75, C ≥ 60, D ≥ 40, F < 40.

A function is **flagged (⚠)** when its score is below 60 or any single metric reaches its
`bad` threshold, whatever its file's score. Each score lists its biggest contributors as
reasons, e.g. `cognitive 34 (ok ≤15)` (text and JSON). In the HTML report, each value that
costs points is bold red instead; hovering it shows its threshold, and flagged
functions have a red row. Unreachable code also
flags a function and is listed first among its reasons, but does not lower its score.

A class is a **god class** when it is both complex and big: WMC ≥ 50, and either 20 or
more methods or 500 or more SLOC. God classes are listed first among their file's reasons
and in their own report section, but do not change any score: their methods are already
scored as functions.

The thresholds and weights are constants at the top of `src/snarl/scoring.py`.

## Languages

| Language | Extensions |
|---|---|
| Python | `.py` |
| JavaScript | `.js .mjs .cjs .jsx` |
| TypeScript | `.ts .mts .cts .tsx` |
| Go | `.go` |
| Java | `.java` |
| C | `.c .h` |
| C++ | `.cpp .cc .cxx .hpp .hh .hxx` |
| C# | `.cs` |
| Rust | `.rs` |
| Ruby | `.rb` |
| PHP | `.php` |
| Kotlin | `.kt .kts` |

Every language goes through the same tree-sitter walk. A language is described by a
`LanguageSpec` in `src/snarl/languages/registry.py`, which says which syntax node
types are functions, branches, else-if forms, case arms, boolean operators and so on.
Adding a language means adding a spec and a fixture in `tests/fixtures/`.

## Layout

```
src/snarl/
  cli.py               command line, builds the report
  discovery.py         file walking, excludes, .gitignore
  git.py               ls-files, churn, authors, changed files
  analyzer.py          parsing, skip rules, process pool
  languages/           LanguageSpec and the per-language specs
  metrics/function.py  the single tree walk: per-function metrics and per-line data
  metrics/file.py      file-level stats and duplication fingerprints
  metrics/duplication.py  duplicated lines across files
  scoring.py           thresholds, weights, scores, grades, flags
  report/              text, json and html output
```

## Development

Set up a virtualenv as in [For development](#for-development), then:

```bash
pytest
```

```bash
ruff check src tests
```

## Releasing

Pushing a version tag publishes that version to PyPI and creates a GitHub release
(`.github/workflows/release.yml`). The workflow runs lint and tests first, checks that the
tag matches the version in `pyproject.toml`, and builds and tests the wheel. It publishes
with PyPI trusted publishing, so no API token is stored in GitHub.

One-time setup on [pypi.org](https://pypi.org/manage/account/publishing/): add a pending
trusted publisher for project `snarl` with owner `Rikul`, repository `snarl`, workflow
`release.yml` and environment `pypi`. Optionally, add yourself as a required reviewer of the
`pypi` environment in the repository's Settings → Environments, so each publish waits for
your approval.

For each release, bump `version` in `pyproject.toml`, commit, then tag and push:

```bash
git tag v0.2.0
```

```bash
git push origin main v0.2.0
```

Running the workflow by hand from the Actions tab is a dry run: it builds and checks the
package but does not publish.

## License

Apache License 2.0. See [LICENSE](LICENSE).
