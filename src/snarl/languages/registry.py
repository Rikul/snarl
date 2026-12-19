"""Language specs for every supported language."""

from __future__ import annotations

import re

from .spec import LanguageSpec


def fs(*items: str) -> frozenset[str]:
    return frozenset(items)


PYTHON = LanguageSpec(
    name="py",
    grammar="python",
    extensions=(".py",),
    aliases=("python",),
    function_nodes=fs("function_definition"),
    lambda_nodes=fs("lambda"),
    class_nodes=fs("class_definition"),
    if_nodes=fs("if_statement"),
    branch_nodes=fs("for_statement", "while_statement", "except_clause", "conditional_expression"),
    else_if_nodes=fs("elif_clause"),
    else_nodes=fs("else_clause"),
    switch_nodes=fs("match_statement"),
    case_nodes=fs("case_clause"),
    ccn_only_nodes=fs("if_clause"),
    bool_ops=fs("and", "or"),
    return_nodes=fs("return_statement", "raise_statement"),
    comment_nodes=fs("comment", "docstring"),
    docstring_statements=True,  # older grammars parse docstrings as expression statements
    import_nodes=fs("import_statement", "import_from_statement"),
    param_list_nodes=fs("parameters", "lambda_parameters"),
    ignored_params=fs("self", "cls"),
    call_nodes=fs("call"),
)

_JS_COMMON = dict(
    function_nodes=fs(
        "function_declaration", "generator_function_declaration", "method_definition"
    ),
    lambda_nodes=fs("arrow_function", "function_expression", "function", "generator_function"),
    class_nodes=fs("class_declaration", "class", "abstract_class_declaration"),
    if_nodes=fs("if_statement"),
    branch_nodes=fs(
        "for_statement", "for_in_statement", "while_statement", "do_statement",
        "catch_clause", "ternary_expression",
    ),
    else_nodes=fs("else_clause"),
    switch_nodes=fs("switch_statement"),
    case_nodes=fs("switch_case"),
    bool_ops=fs("&&", "||", "??"),
    return_nodes=fs("return_statement", "throw_statement"),
    import_nodes=fs("import_statement"),
    param_list_nodes=fs("formal_parameters"),
    call_nodes=fs("call_expression"),
    body_required=True,
)

JAVASCRIPT = LanguageSpec(
    name="js", grammar="javascript", extensions=(".js", ".mjs", ".cjs", ".jsx"),
    aliases=("javascript",), **_JS_COMMON,
)
TYPESCRIPT = LanguageSpec(
    name="ts", grammar="typescript", extensions=(".ts", ".mts", ".cts"),
    aliases=("typescript",), **_JS_COMMON,
)
TSX = LanguageSpec(name="tsx", grammar="tsx", extensions=(".tsx",), **_JS_COMMON)

GO = LanguageSpec(
    name="go",
    grammar="go",
    extensions=(".go",),
    aliases=("golang",),
    function_nodes=fs("function_declaration", "method_declaration"),
    lambda_nodes=fs("func_literal"),
    if_nodes=fs("if_statement"),
    branch_nodes=fs("for_statement"),
    switch_nodes=fs("expression_switch_statement", "type_switch_statement", "select_statement"),
    case_nodes=fs("expression_case", "type_case", "communication_case"),
    return_nodes=fs("return_statement"),
    import_nodes=fs("import_spec"),
    param_list_nodes=fs("parameter_list"),
    call_nodes=fs("call_expression"),
)

JAVA = LanguageSpec(
    name="java",
    grammar="java",
    extensions=(".java",),
    function_nodes=fs(
        "method_declaration", "constructor_declaration", "compact_constructor_declaration"
    ),
    lambda_nodes=fs("lambda_expression"),
    class_nodes=fs(
        "class_declaration", "interface_declaration", "enum_declaration", "record_declaration"
    ),
    if_nodes=fs("if_statement"),
    branch_nodes=fs(
        "for_statement", "enhanced_for_statement", "while_statement", "do_statement",
        "catch_clause", "ternary_expression",
    ),
    switch_nodes=fs("switch_expression", "switch_statement"),
    case_nodes=fs("switch_label"),
    return_nodes=fs("return_statement", "throw_statement"),
    comment_nodes=fs("line_comment", "block_comment", "comment"),
    import_nodes=fs("import_declaration"),
    param_list_nodes=fs("formal_parameters"),
    call_nodes=fs("method_invocation"),
    body_required=True,
)

C = LanguageSpec(
    name="c",
    grammar="c",
    extensions=(".c", ".h"),
    function_nodes=fs("function_definition"),
    if_nodes=fs("if_statement"),
    branch_nodes=fs("for_statement", "while_statement", "do_statement", "conditional_expression"),
    else_nodes=fs("else_clause"),
    switch_nodes=fs("switch_statement"),
    case_nodes=fs("case_statement"),
    return_nodes=fs("return_statement"),
    import_nodes=fs("preproc_include"),
    param_list_nodes=fs("parameter_list"),
    ignored_params=fs("void"),
    call_nodes=fs("call_expression"),
)

CPP = LanguageSpec(
    name="cpp",
    grammar="cpp",
    extensions=(".cpp", ".cc", ".cxx", ".c++", ".hpp", ".hh", ".hxx", ".h++"),
    aliases=("c++",),
    function_nodes=fs("function_definition"),
    lambda_nodes=fs("lambda_expression"),
    class_nodes=fs("class_specifier", "struct_specifier", "namespace_definition"),
    if_nodes=fs("if_statement"),
    branch_nodes=fs(
        "for_statement", "for_range_loop", "while_statement", "do_statement",
        "catch_clause", "conditional_expression",
    ),
    else_nodes=fs("else_clause"),
    switch_nodes=fs("switch_statement"),
    case_nodes=fs("case_statement"),
    return_nodes=fs("return_statement", "throw_expression", "throw_statement"),
    import_nodes=fs("preproc_include"),
    param_list_nodes=fs("parameter_list"),
    ignored_params=fs("void"),
    call_nodes=fs("call_expression"),
)

CSHARP = LanguageSpec(
    name="cs",
    grammar="csharp",
    extensions=(".cs",),
    aliases=("csharp", "c#"),
    function_nodes=fs(
        "method_declaration", "constructor_declaration", "destructor_declaration",
        "local_function_statement", "operator_declaration", "conversion_operator_declaration",
        "accessor_declaration",
    ),
    lambda_nodes=fs("lambda_expression", "anonymous_method_expression"),
    class_nodes=fs(
        "class_declaration", "struct_declaration", "interface_declaration",
        "record_declaration", "property_declaration",
    ),
    if_nodes=fs("if_statement"),
    branch_nodes=fs(
        "for_statement", "foreach_statement", "while_statement", "do_statement",
        "catch_clause", "conditional_expression",
    ),
    switch_nodes=fs("switch_statement", "switch_expression"),
    case_nodes=fs("switch_section", "switch_expression_arm"),
    bool_ops=fs("&&", "||", "??"),
    return_nodes=fs("return_statement", "throw_statement", "throw_expression"),
    import_nodes=fs("using_directive"),
    param_list_nodes=fs("parameter_list"),
    call_nodes=fs("invocation_expression"),
    body_required=True,
)

RUST = LanguageSpec(
    name="rust",
    grammar="rust",
    extensions=(".rs",),
    aliases=("rs",),
    function_nodes=fs("function_item"),
    lambda_nodes=fs("closure_expression"),
    class_nodes=fs("impl_item", "trait_item", "mod_item"),
    if_nodes=fs("if_expression"),
    branch_nodes=fs("for_expression", "while_expression", "loop_expression"),
    else_nodes=fs("else_clause"),
    switch_nodes=fs("match_expression"),
    case_nodes=fs("match_arm"),
    return_nodes=fs("return_expression"),
    comment_nodes=fs("line_comment", "block_comment"),
    import_nodes=fs("use_declaration"),
    param_list_nodes=fs("parameters", "closure_parameters"),
    ignored_param_nodes=fs("self_parameter"),
    call_nodes=fs("call_expression"),
    body_required=True,
)

RUBY = LanguageSpec(
    name="ruby",
    grammar="ruby",
    extensions=(".rb",),
    aliases=("rb",),
    function_nodes=fs("method", "singleton_method"),
    lambda_nodes=fs("block", "do_block", "lambda"),
    class_nodes=fs("class", "module", "singleton_class"),
    if_nodes=fs("if", "unless"),
    branch_nodes=fs(
        "while", "until", "for", "rescue", "conditional", "if_modifier", "unless_modifier",
        "while_modifier", "until_modifier", "rescue_modifier",
    ),
    else_if_nodes=fs("elsif"),
    else_nodes=fs("else"),
    switch_nodes=fs("case", "case_match"),
    case_nodes=fs("when", "in_clause"),
    bool_ops=fs("&&", "||", "and", "or"),
    return_nodes=fs("return"),
    import_regex=re.compile(r"^\s*(require|require_relative|load)\b", re.MULTILINE),
    param_list_nodes=fs("method_parameters", "block_parameters", "lambda_parameters"),
    call_nodes=fs("call"),
)

PHP = LanguageSpec(
    name="php",
    grammar="php",
    extensions=(".php",),
    function_nodes=fs("function_definition", "method_declaration"),
    lambda_nodes=fs(
        "anonymous_function", "arrow_function", "anonymous_function_creation_expression"
    ),
    class_nodes=fs(
        "class_declaration", "interface_declaration", "trait_declaration", "enum_declaration"
    ),
    if_nodes=fs("if_statement"),
    branch_nodes=fs(
        "foreach_statement", "for_statement", "while_statement", "do_statement",
        "catch_clause", "conditional_expression",
    ),
    else_if_nodes=fs("else_if_clause"),
    else_nodes=fs("else_clause"),
    switch_nodes=fs("switch_statement", "match_expression"),
    case_nodes=fs("case_statement", "match_conditional_expression"),
    bool_ops=fs("&&", "||", "and", "or", "??"),
    return_nodes=fs("return_statement", "throw_expression"),
    import_nodes=fs("namespace_use_declaration"),
    param_list_nodes=fs("formal_parameters"),
    call_nodes=fs("function_call_expression", "member_call_expression"),
    body_required=True,
)

KOTLIN = LanguageSpec(
    name="kotlin",
    grammar="kotlin",
    extensions=(".kt", ".kts"),
    aliases=("kt",),
    function_nodes=fs("function_declaration", "secondary_constructor", "getter", "setter"),
    lambda_nodes=fs("lambda_literal", "anonymous_function"),
    class_nodes=fs("class_declaration", "object_declaration", "companion_object"),
    if_nodes=fs("if_expression"),
    branch_nodes=fs("for_statement", "while_statement", "do_while_statement", "catch_block"),
    switch_nodes=fs("when_expression"),
    case_nodes=fs("when_entry"),
    return_nodes=fs("jump_expression"),
    comment_nodes=fs("line_comment", "multiline_comment", "comment"),
    import_nodes=fs("import_header"),
    param_list_nodes=fs("function_value_parameters", "lambda_parameters"),
    call_nodes=fs("call_expression"),
    body_required=True,
)

ALL_SPECS: tuple[LanguageSpec, ...] = (
    PYTHON, JAVASCRIPT, TYPESCRIPT, TSX, GO, JAVA, C, CPP, CSHARP, RUST, RUBY, PHP, KOTLIN,
)

_BY_EXT = {ext: spec for spec in ALL_SPECS for ext in spec.extensions}
_BY_NAME = {n: spec for spec in ALL_SPECS for n in (spec.name, spec.grammar, *spec.aliases)}


def spec_for_path(path: str) -> LanguageSpec | None:
    dot = path.rfind(".")
    if dot == -1:
        return None
    return _BY_EXT.get(path[dot:].lower())


def spec_by_name(name: str) -> LanguageSpec | None:
    return _BY_NAME.get(name.strip().lower())


def resolve_langs(csv: str | None) -> set[str] | None:
    """Turn `--lang py,ts` into a set of spec names. Raises ValueError on unknown names.

    `ts` also selects `tsx`, since both are TypeScript.
    """
    if csv is None:
        return None
    out: set[str] = set()
    for part in csv.split(","):
        if not part.strip():
            continue
        spec = spec_by_name(part)
        if spec is None:
            known = ", ".join(s.name for s in ALL_SPECS)
            raise ValueError(f"unknown language {part.strip()!r} (known: {known})")
        out.add(spec.name)
        if spec.name == "ts":
            out.add("tsx")
    if not out:
        # `--lang ",,"` names no language. Returning an empty set would switch filtering
        # off (an empty set is falsy), silently analyzing everything instead of nothing.
        raise ValueError(f"no language named in {csv!r} (expected a list like py,ts)")
    return out
