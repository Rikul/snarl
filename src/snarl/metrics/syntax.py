"""Reading tree-sitter nodes: names, parameters, exits, conditions and callees.

Every function here looks only at a node (and the language spec), never at the state of
a walk, so the walker in `function.py` is left with the walk itself.
"""

from __future__ import annotations

import re

from ..languages.spec import LanguageSpec

NAME_TYPES = frozenset({
    "identifier", "simple_identifier", "type_identifier", "field_identifier",
    "property_identifier", "constant", "name", "qualified_identifier", "destructor_name",
    "operator_name", "scoped_identifier", "word", "private_property_identifier",
})
LAMBDA_NAME_PARENTS = frozenset({
    "variable_declarator", "assignment", "assignment_expression", "pair",
    "public_field_definition", "field_definition", "property_declaration",
    "short_var_declaration", "let_declaration", "init_declarator", "variable_declaration",
    "property_assignment", "local_variable_declaration",
})
LAMBDA_NAME_FIELDS = ("name", "left", "key", "property", "pattern", "declarator")
BODY_TYPES = frozenset({
    "block", "statement_block", "compound_statement", "function_body", "constructor_body",
    "arrow_expression_clause", "body_statement", "statements",
})
PARAM_SEPARATORS = frozenset({"keyword_separator", "positional_separator"})
ACCESSOR_TOKENS = frozenset({"get", "set", "init", "add", "remove"})
_IDENT_RE = re.compile(r"[A-Za-z_$][\w$]*")

# A callee split into receiver and name: `self.foo` -> ("self", "foo"), `foo` -> (None, "foo").
# `this.#walk` (JS private) and `this.<T>foo` (Java explicit generics) are calls to `walk`/`foo`.
_CALLEE_RE = re.compile(
    r"(?:(?P<recv>.+?)(?:\?\.|\.|::|->))?(?:<[^<>]*>)?#?(?P<name>[A-Za-z_$][\w$]*)")
_CALL_LEAD = re.compile(r"[\w$)\]>]")  # what a call's `(` follows: a name, `)`, `]` or `>`
# Receivers that refer to the function's own object or class, so `self.foo()` inside
# `foo` is recursion while `super().foo()` or `other.foo()` is not.
SELF_RECEIVERS = frozenset({"self", "this", "Self", "cls", "static", "$this"})

# Nodes that wrap a boolean expression without ending it: `not (a and b) and c` is one
# condition with two operators.
CONDITION_WRAPPERS = frozenset({
    "parenthesized_expression", "parenthesized_statements", "not_operator", "unary",
    "unary_expression", "unary_op_expression", "prefix_expression", "prefix_unary_expression",
})
# Null-coalescing counts for CCN but does not make a condition compound.
NON_LOGICAL_OPS = frozenset({"??"})

# Statement lists: a statement after an exit in one of these can never run.
STATEMENT_LISTS = BODY_TYPES | frozenset({
    "statement_list", "then", "else", "switch_block_statement_group", "switch_case",
    "switch_default", "switch_section", "case_statement", "default_statement",
    "expression_case", "default_case", "type_case", "communication_case", "case_clause",
})
# Exits besides the language's return_nodes (Kotlin's jump_expression covers its own).
JUMP_TYPES = frozenset({
    "break_statement", "continue_statement", "break", "next", "redo", "retry",
    "break_expression", "continue_expression",
})
# Siblings that can be reached in other ways: goto labels, case labels, Ruby rescue/ensure.
REACHABLE_SIBLINGS = frozenset({
    "labeled_statement", "rescue", "ensure", "else", "elsif", "when", "switch_label",
    "case_switch_label", "case_pattern_switch_label", "default_switch_label",
})


def text(node) -> str:
    return node.text.decode("utf-8", "replace") if node is not None else ""


def short_name(name: str) -> str:
    """Last identifier in a (possibly qualified) name: `A::b` -> `b`, `self.foo` -> `foo`."""
    found = _IDENT_RE.findall(name)
    return found[-1] if found else name


def is_literal(node_type: str) -> bool:
    """String and number tokens, which duplication detection normalizes."""
    t = node_type
    return ("string" in t or "number" in t or "integer" in t or "float" in t
            or t.endswith("literal") or t == "escape_sequence")


# ---- names ----------------------------------------------------------------------------
def _first_name(node) -> str | None:
    for c in node.named_children:
        if c.type in NAME_TYPES:
            return text(c)
    return None


def _declarator_name(node) -> str | None:
    """Name at the end of a C/C++ declarator chain."""
    d = node.child_by_field_name("declarator")
    while d is not None:
        if d.type in NAME_TYPES:
            return text(d)
        nxt = d.child_by_field_name("declarator")
        if nxt is None:
            return _first_name(d)
        d = nxt
    return None


def fn_name(node) -> str | None:
    n = node.child_by_field_name("name")
    if n is not None:
        return text(n)
    name = _declarator_name(node)
    if name is None:  # not `or`: an empty (error-recovered) name stops the search too
        name = _first_name(node)
    if name is not None:
        return name
    for c in node.children:  # C# accessors: `get { ... }`
        if not c.is_named and c.type in ACCESSOR_TOKENS:
            return c.type
    return None


def lambda_name(node) -> str:
    """The name an anonymous function is assigned to, or `<anonymous>`."""
    p = node.parent
    if p is None or p.type not in LAMBDA_NAME_PARENTS:
        return "<anonymous>"
    for f in LAMBDA_NAME_FIELDS:
        n = p.child_by_field_name(f)
        if n is not None and n.id != node.id:
            txt = text(n)
            if "\n" not in txt and len(txt) <= 60:
                return txt
    return "<anonymous>"


def scope_name(node) -> str:
    """A scope's name. Rust `impl<T> Foo<T>` is `Foo`, so all impls of a type match; an
    unnamed class takes the name it is assigned to (`const A = class {...}` -> `A`)."""
    n = node.child_by_field_name("name") or node.child_by_field_name("type")
    if n is not None and n.type == "generic_type":
        n = n.child_by_field_name("type") or n
    if n is not None:
        return text(n)
    return _first_name(node) or lambda_name(node)


def go_receiver(node) -> tuple[str | None, str | None]:
    """(type, variable) of a Go method receiver: `func (s *Tree) f()` -> (Tree, s)."""
    recv = node.child_by_field_name("receiver")
    if recv is None:
        return None, None
    decl = next((c for c in recv.named_children if c.type == "parameter_declaration"), None)
    var = text(decl.child_by_field_name("name")) if decl is not None else ""
    stack = [recv]
    while stack:
        n = stack.pop()
        if n.type == "type_identifier":
            return text(n), var or None
        stack.extend(reversed(n.named_children))
    return None, var or None


# ---- functions ------------------------------------------------------------------------
def has_body(node) -> bool:
    if node.child_by_field_name("body") is not None:
        return True
    return any(c.type in BODY_TYPES for c in node.named_children)


def param_list(node, spec: LanguageSpec):
    pl = node.child_by_field_name("parameters") or node.child_by_field_name("parameter")
    if pl is not None:
        return pl
    todo = list(node.named_children)
    while todo:
        c = todo.pop(0)
        if c.type in spec.param_list_nodes:
            return c
        if c.type in BODY_TYPES:
            continue
        if c.child_by_field_name("declarator") is not None or c.type.endswith("declarator"):
            todo.extend(c.named_children)
    return None


def _is_param(node, spec: LanguageSpec) -> bool:
    t = node.type
    if t in spec.comment_nodes or t in spec.ignored_param_nodes or t in PARAM_SEPARATORS:
        return False
    return text(node) not in spec.ignored_params


def count_params(node, spec: LanguageSpec) -> int:
    pl = param_list(node, spec)
    if pl is None:
        return 0
    if pl.type in NAME_TYPES:  # e.g. JS `x => x`
        return 1
    # Go `a, b int` is one parameter_declaration with two names.
    return sum(max(1, len(c.children_by_field_name("name")))
               for c in pl.named_children if _is_param(c, spec))


def is_docstring(node, spec: LanguageSpec) -> bool:
    return (spec.docstring_statements and node.type == "expression_statement"
            and node.named_child_count == 1 and node.named_children[0].type == "string")


# ---- branches -------------------------------------------------------------------------
def is_default_case(node) -> bool:
    for c in node.children:
        if not c.is_named and c.type in ("default", "else"):
            return True
    named = node.named_children
    return bool(named) and text(named[0]).strip() == "_"


def sole_if(node, spec: LanguageSpec):
    """If `node` (an else wrapper) holds just one if statement, return it."""
    named = [c for c in node.named_children if c.type not in spec.comment_nodes]
    if len(named) != 1:
        return None
    if named[0].type in spec.if_nodes:
        return named[0]
    if named[0].type in BODY_TYPES:
        return None
    return sole_if(named[0], spec)


# ---- exits and unreachable code -------------------------------------------------------
def is_return_jump(node) -> bool:
    """Kotlin jump_expression that returns or throws (not break/continue)."""
    first = node.children[0].type if node.child_count else ""
    return first.startswith("return") or first == "throw"


def is_exit(node, spec: LanguageSpec) -> bool:
    if node.type == "expression_statement" and node.named_child_count == 1:
        node = node.named_children[0]  # Rust `return x;`, C++ `throw e;`
    return node.type in spec.return_nodes or node.type in JUMP_TYPES


def count_unreachable(node, spec: LanguageSpec) -> int:
    """Statements in this statement list that follow an exit."""
    count, exited = 0, False
    for c in node.named_children:
        t = c.type
        if t in spec.comment_nodes:
            continue
        if t in REACHABLE_SIBLINGS or t in spec.case_nodes:
            exited = False
        elif exited:
            # Declarations are hoisted in JS and harmless elsewhere: skip, don't count.
            count += t not in spec.function_nodes and t not in spec.class_nodes
        elif is_exit(c, spec):
            exited = True
    return count


# ---- boolean operators ----------------------------------------------------------------
def continues_sequence(op) -> bool:
    """Whether boolean operator `op` continues a run of the same operator (`a && b && c`)."""
    p = op.parent
    pp = p.parent if p is not None else None
    return (pp is not None and pp.type == p.type
            and any(not ch.is_named and ch.type == op.type for ch in pp.children))


def _is_logical(node, spec: LanguageSpec) -> bool:
    return any(not c.is_named and c.type in spec.bool_ops and c.type not in NON_LOGICAL_OPS
               for c in node.children)


def condition_root(node, spec: LanguageSpec):
    """The outermost boolean expression (or wrapper) that `node` belongs to."""
    while (p := node.parent) is not None and (p.type in CONDITION_WRAPPERS
                                              or _is_logical(p, spec)):
        node = p
    return node


# ---- calls ----------------------------------------------------------------------------
def callee_text(call) -> str | None:
    """The called expression without whitespace: `self.repo.save`, `$this->f`, `foo`."""
    callee = (call.child_by_field_name("function") or call.child_by_field_name("method")
              or call.child_by_field_name("name"))
    if callee is None and call.named_child_count:
        callee = call.named_children[0]
    if callee is None:
        return None
    # From the call's start to the callee's end, so Java/Ruby/PHP calls whose callee
    # field is only the method name still carry their receiver.
    raw = call.text[:callee.end_byte - call.start_byte].decode("utf-8", "replace")
    return "".join(raw.split())


def callee_key(callee: str) -> str:
    """What fan-out counts as one callee: each call's arguments collapsed, so
    `Path(a).resolve` -> `Path().resolve`. Grouping parentheses keep their contents, so
    `(*fp)` and `(*gp)` stay two callees."""
    out, i, n = [], 0, len(callee)
    while i < n:
        ch = callee[i]
        if ch == "(" and out and _CALL_LEAD.match(out[-1][-1]):
            depth = 0
            while i < n:  # skip to the matching `)`
                depth += {"(": 1, ")": -1}.get(callee[i], 0)
                i += 1
                if depth == 0:
                    break
            out.append("()")
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def is_self_call(callee: str, name: str, owners: frozenset) -> bool:
    """`name()`, or `name` called through one of `owners` (self, this, the class...)."""
    m = _CALLEE_RE.fullmatch(callee)
    return m is not None and m["name"] == name and (m["recv"] is None or m["recv"] in owners)


def is_require(call) -> bool:
    """`require("x")` (CommonJS import): a bare `require` called with one string."""
    fn = call.child_by_field_name("function")
    args = call.child_by_field_name("arguments")
    if fn is None or args is None or fn.type != "identifier" or fn.text != b"require":
        return False
    named = args.named_children
    return len(named) == 1 and named[0].type in ("string", "template_string")
