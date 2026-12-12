"""LanguageSpec: maps tree-sitter node types onto the concepts the metrics need.

Every metric is computed by one generic walk over the syntax tree; a language only has to
say which node types play which role.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class LanguageSpec:
    name: str  # short id used on the CLI, e.g. "py"
    grammar: str  # tree-sitter-language-pack grammar name
    extensions: tuple[str, ...]
    aliases: tuple[str, ...] = ()

    # Named functions/methods: each becomes its own scored function.
    function_nodes: frozenset[str] = frozenset()
    # Anonymous functions: inlined into the enclosing function (adding nesting), or scored
    # on their own when they are not inside any function.
    lambda_nodes: frozenset[str] = frozenset()
    # Scopes used to build qualified names (classes, impls, modules...).
    class_nodes: frozenset[str] = frozenset()

    # If statements (needed to recognise `else if` chains). Also count as branches.
    if_nodes: frozenset[str] = frozenset()
    # Other branches: loops, catch, ternary. +1 CCN, +1 + nesting cognitive, nest children.
    branch_nodes: frozenset[str] = frozenset()
    # Dedicated else-if node types (Python elif_clause, Ruby elsif, PHP else_if_clause).
    else_if_nodes: frozenset[str] = frozenset()
    # Else nodes (else_clause, Ruby else). +1 cognitive unless they wrap an else-if.
    else_nodes: frozenset[str] = frozenset()
    # Switch/match: +1 + nesting cognitive, nests children, no CCN of its own.
    switch_nodes: frozenset[str] = frozenset()
    # Case arms: +1 CCN each, except default arms.
    case_nodes: frozenset[str] = frozenset()
    # Counted for CCN only (e.g. comprehension `if`).
    ccn_only_nodes: frozenset[str] = frozenset()
    # Boolean operator tokens (+1 CCN each; +1 cognitive per sequence of like operators).
    bool_ops: frozenset[str] = frozenset({"&&", "||"})

    return_nodes: frozenset[str] = frozenset()
    comment_nodes: frozenset[str] = frozenset({"comment"})
    # A statement consisting only of a string literal counts as a comment (docstrings).
    docstring_statements: bool = False
    import_nodes: frozenset[str] = frozenset()
    import_regex: re.Pattern | None = None  # for languages where imports are plain calls
    param_list_nodes: frozenset[str] = frozenset()
    ignored_params: frozenset[str] = frozenset()  # e.g. self, cls
    ignored_param_nodes: frozenset[str] = frozenset()  # e.g. Rust self_parameter
    call_nodes: frozenset[str] = frozenset()
    # Function nodes that are skipped when they have no body (declarations, auto-properties).
    body_required: bool = False

    extra: dict = field(default_factory=dict, hash=False, compare=False)
