"""One generic walk over a tree-sitter syntax tree that measures every function.

Per function it computes:
- ccn: cyclomatic complexity (1 + decisions + boolean operators + non-default case arms)
- cognitive: SonarSource-style cognitive complexity (structural +1, plus the current nesting
  level for nesting structures; +1 per sequence of like boolean operators; +1 for recursion)
- nesting: deepest level of nested control structures
- params, exits (return/throw/raise), closure_depth (nested anonymous functions), sloc
- condition_ops: the most boolean operators in any one condition (`a and b and c` -> 2)
- fan_out: distinct functions called, by callee text (`self.save` and `db.save` are two)
- unreachable: statements that follow a return/throw/raise/break/continue in the same block

Per class (methods grouped by their class; Go methods by receiver type, and separate Rust
`impl` blocks of one type together) it computes methods, sloc and WMC (summed CCN).

The same walk also collects the per-line data the file-level metrics need (code rows,
comment rows, tokens per line), so each file is walked only once.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from ..languages.spec import LanguageSpec
from ..models import ClassMetrics, FunctionMetrics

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
_CALLEE_RE = re.compile(r"(?:(?P<recv>.+?)(?:\?\.|\.|::|->))?(?P<name>[A-Za-z_$][\w$]*)")
# Receivers that refer to the function's own object or class, so `self.foo()` inside
# `foo` is recursion while `super().foo()` or `other.foo()` is not.
_ARGS_RE = re.compile(r"\(.*\)")  # call arguments inside a callee: `a(x).b` -> `a().b`
SELF_RECEIVERS = frozenset({"self", "this", "Self", "cls", "static", "$this"})
# Nodes that wrap a boolean expression without ending it: `not (a and b) and c` is one
# condition with two operators.
CONDITION_WRAPPERS = frozenset({
    "parenthesized_expression", "parenthesized_statements", "not_operator", "unary",
    "unary_expression", "unary_op_expression", "prefix_expression", "prefix_unary_expression",
})
# Scopes in class_nodes that are not classes: they name things but hold free functions.
NOT_CLASSES = frozenset({
    "namespace_definition", "namespace_declaration", "mod_item", "property_declaration",
})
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
# Null-coalescing counts for CCN but does not make a condition compound.
NON_LOGICAL_OPS = frozenset({"??"})


def _text(node) -> str:
    return node.text.decode("utf-8", "replace") if node is not None else ""


def _short_name(text: str) -> str:
    """Last identifier in a (possibly qualified) name: `A::b` -> `b`, `self.foo` -> `foo`."""
    found = _IDENT_RE.findall(text)
    return found[-1] if found else text


@dataclass
class _Fn:
    node: object
    name: str
    short: str
    params: int
    ccn: int = 1
    cog: int = 0
    depth: int = 0
    exits: int = 0
    closure: int = 0
    condition_ops: int = 0
    unreachable: int = 0
    recursive: bool = False
    owners: frozenset = frozenset()  # receivers that mean "this object or class"
    callees: set = field(default_factory=set)
    cls: tuple | None = None  # key of the class this function's code belongs to
    children: list = field(default_factory=list)


@dataclass
class _Class:
    key: tuple
    spans: list = field(default_factory=list)   # class nodes (or Go methods) it is made of
    nested: list = field(default_factory=list)  # class nodes inside it, excluded from sloc
    methods: int = 0
    fns: list = field(default_factory=list)     # methods plus functions nested in them


@dataclass(slots=True)
class _Frame:
    nesting: int = 0
    fn: _Fn | None = None
    scope: tuple = ()
    lam: int = 0                # depth of anonymous functions inside the current function
    chain: int | None = None    # nesting for else/elif children (set for if and branches)
    else_tokens: bool = False   # watch for bare `else` tokens among the children (ifs only)
    cls: tuple | None = None    # class whose body this is (directly, not inside a function)


@dataclass
class WalkResult:
    functions: list[FunctionMetrics]
    code_rows: bytearray
    comment_rows: bytearray
    comments: list[str]
    import_count: int
    line_tokens: dict[int, list[bytes]]
    classes: list[ClassMetrics] = field(default_factory=list)


class _Walker:
    def __init__(self, spec: LanguageSpec, total_lines: int):
        self.spec = spec
        self.code_rows = bytearray(total_lines)
        self.comment_rows = bytearray(total_lines)
        self.comments: list[str] = []
        self.imports = 0
        self.line_tokens: dict[int, list[bytes]] = {}
        self.fns: list[tuple[_Fn, str]] = []  # (fn, qualified name)
        self.classes: dict[tuple, _Class] = {}
        self.forced_else_if: set[int] = set()
        self.condition_ops: dict[int, int] = {}  # condition root id -> boolean operators

    # ---- naming helpers -------------------------------------------------------------
    def fn_name(self, node) -> str | None:
        n = node.child_by_field_name("name")
        if n is not None:
            return _text(n)
        d = node.child_by_field_name("declarator")  # C/C++ declarator chain
        while d is not None:
            if d.type in NAME_TYPES:
                return _text(d)
            nxt = d.child_by_field_name("declarator")
            if nxt is None:
                for c in d.named_children:
                    if c.type in NAME_TYPES:
                        return _text(c)
            d = nxt
        for c in node.named_children:
            if c.type in NAME_TYPES:
                return _text(c)
        for c in node.children:
            if not c.is_named and c.type in ACCESSOR_TOKENS:
                return c.type
        return None

    def lambda_name(self, node) -> str:
        p = node.parent
        if p is not None and p.type in LAMBDA_NAME_PARENTS:
            for f in LAMBDA_NAME_FIELDS:
                n = p.child_by_field_name(f)
                if n is not None and n.id != node.id:
                    txt = _text(n)
                    if "\n" not in txt and len(txt) <= 60:
                        return txt
        return "<anonymous>"

    def scope_name(self, node) -> str:
        n = node.child_by_field_name("name") or node.child_by_field_name("type")
        if n is not None:
            return _text(n)
        for c in node.named_children:
            if c.type in NAME_TYPES:
                return _text(c)
        return "<anonymous>"

    def go_receiver(self, node) -> tuple[str | None, str | None]:
        """(type, variable) of a Go method receiver: `func (s *Tree) f()` -> (Tree, s)."""
        recv = node.child_by_field_name("receiver")
        if recv is None:
            return None, None
        decl = next((c for c in recv.named_children if c.type == "parameter_declaration"), None)
        var = decl.child_by_field_name("name") if decl is not None else None
        stack = [recv]
        while stack:
            n = stack.pop()
            if n.type == "type_identifier":
                return _text(n), _text(var) or None
            stack.extend(reversed(n.named_children))
        return None, _text(var) or None

    # ---- function facts -------------------------------------------------------------
    def has_body(self, node) -> bool:
        if node.child_by_field_name("body") is not None:
            return True
        return any(c.type in BODY_TYPES for c in node.named_children)

    def param_list(self, node):
        pl = node.child_by_field_name("parameters") or node.child_by_field_name("parameter")
        if pl is not None:
            return pl
        todo = list(node.named_children)
        while todo:
            c = todo.pop(0)
            if c.type in self.spec.param_list_nodes:
                return c
            if c.type in BODY_TYPES:
                continue
            d = c.child_by_field_name("declarator")
            if d is not None or c.type.endswith("declarator"):
                todo.extend(c.named_children)
        return None

    def count_params(self, node) -> int:
        pl = self.param_list(node)
        if pl is None:
            return 0
        if pl.type in NAME_TYPES:  # e.g. JS `x => x`
            return 1
        spec = self.spec
        count = 0
        for c in pl.named_children:
            if (c.type in spec.comment_nodes or c.type in spec.ignored_param_nodes
                    or c.type in PARAM_SEPARATORS):
                continue
            if _text(c) in spec.ignored_params:
                continue
            names = c.children_by_field_name("name")
            count += max(1, len(names))
        return count

    def is_default_case(self, node) -> bool:
        for c in node.children:
            if not c.is_named and c.type in ("default", "else"):
                return True
        named = node.named_children
        return bool(named) and _text(named[0]).strip() == "_"

    def sole_if(self, node):
        """If `node` (an else wrapper) holds just one if statement, return it."""
        named = [c for c in node.named_children if c.type not in self.spec.comment_nodes]
        if len(named) == 1:
            if named[0].type in self.spec.if_nodes:
                return named[0]
            if named[0].type not in BODY_TYPES:
                return self.sole_if(named[0])
        return None

    # ---- the walk -------------------------------------------------------------------
    def leaf(self, node, fn: _Fn | None):
        sr, er = node.start_point[0], node.end_point[0]
        if node.end_byte > node.start_byte:
            for r in range(sr, er + 1):
                self.code_rows[r] = 1
            t = node.type
            if ("string" in t or "number" in t or "integer" in t or "float" in t
                    or t.endswith("literal") or t == "escape_sequence"):
                tok = b"$L"
            else:
                tok = node.text
            self.line_tokens.setdefault(sr, []).append(tok)
        if fn is not None and not node.is_named and node.type in self.spec.bool_ops:
            fn.ccn += 1
            p = node.parent
            pp = p.parent if p is not None else None
            continues_sequence = (
                pp is not None and pp.type == p.type
                and any(not ch.is_named and ch.type == node.type for ch in pp.children)
            )
            if not continues_sequence:
                fn.cog += 1
            if node.type not in NON_LOGICAL_OPS:
                root = self.condition_root(p).id
                count = self.condition_ops.get(root, 0) + 1
                self.condition_ops[root] = count
                fn.condition_ops = max(fn.condition_ops, count)

    def is_logical(self, node) -> bool:
        ops = self.spec.bool_ops
        return any(not c.is_named and c.type in ops and c.type not in NON_LOGICAL_OPS
                   for c in node.children)

    def condition_root(self, node):
        """The outermost boolean expression (or wrapper) that `node` belongs to."""
        while (p := node.parent) is not None and (p.type in CONDITION_WRAPPERS
                                                  or self.is_logical(p)):
            node = p
        return node

    def comment(self, node):
        sr, er = node.start_point[0], node.end_point[0]
        for r in range(sr, er + 1):
            self.comment_rows[r] = 1
        self.comments.append(_text(node))

    def start_function(self, node, name: str, parent: _Fn | None, scope: tuple,
                       owners: frozenset = frozenset()):
        fn = _Fn(node=node, name=name, short=_short_name(name), params=self.count_params(node),
                 owners=SELF_RECEIVERS | owners | frozenset(scope[-1:]))
        self.fns.append((fn, ".".join(scope + (name,))))
        if parent is not None:
            parent.children.append(fn)
        return fn

    # stack items are (node, frame, is_else_if); a frame describes where a node sits.
    def run(self, root) -> None:
        spec = self.spec
        stack = [(root, _Frame(), False)]
        while stack:
            node, frame, else_if = stack.pop()
            if node.type in spec.comment_nodes or self.is_docstring(node):
                self.comment(node)
            elif node.child_count == 0:
                self.leaf(node, frame.fn)
            else:
                else_if = else_if or node.id in self.forced_else_if
                child = self.enter(node, frame, else_if)
                if child.fn is not None and node.type in STATEMENT_LISTS:
                    child.fn.unreachable += self.count_unreachable(node)
                stack.extend(reversed(self.child_items(node, child)))

    def is_exit(self, node) -> bool:
        if node.type == "expression_statement" and node.named_child_count == 1:
            node = node.named_children[0]  # Rust `return x;`, C++ `throw e;`
        return node.type in self.spec.return_nodes or node.type in JUMP_TYPES

    def count_unreachable(self, node) -> int:
        """Statements in this statement list that follow an exit."""
        spec, count, exited = self.spec, 0, False
        for c in node.named_children:
            t = c.type
            if t in spec.comment_nodes:
                continue
            if t in REACHABLE_SIBLINGS or t in spec.case_nodes:
                exited = False
            elif exited:
                # Declarations are hoisted in JS and harmless elsewhere: skip, don't count.
                count += t not in spec.function_nodes and t not in spec.class_nodes
            elif self.is_exit(c):
                exited = True
        return count

    def is_docstring(self, node) -> bool:
        return (self.spec.docstring_statements and node.type == "expression_statement"
                and node.named_child_count == 1 and node.named_children[0].type == "string")

    def enter(self, node, f: _Frame, else_if: bool) -> _Frame:
        """Account for `node` and return the frame its children are visited in."""
        spec, t = self.spec, node.type
        if t in spec.import_nodes:
            self.imports += 1
        if t in spec.function_nodes and (not spec.body_required or self.has_body(node)):
            return self.enter_function(node, f, self.fn_name(node) or self.lambda_name(node))
        if t in spec.lambda_nodes:
            if f.fn is None:
                return self.enter_function(node, f, self.lambda_name(node))
            f.fn.closure = max(f.fn.closure, f.lam + 1)
            return _Frame(f.nesting + 1, f.fn, f.scope, f.lam + 1)
        if t in spec.class_nodes:
            scope = f.scope + (self.scope_name(node),)
            cls = f.cls if t in NOT_CLASSES else self.add_class(scope, node, f)
            return _Frame(f.nesting, f.fn, scope, f.lam, cls=cls)
        if f.fn is None:
            return _Frame(f.nesting, None, f.scope, f.lam, cls=f.cls)
        child = self.control_flow(node, f, else_if)
        child.cls = f.cls
        return child

    def add_class(self, key: tuple, node, f: _Frame) -> tuple:
        outer = f.cls or (f.fn.cls if f.fn is not None else None)
        if outer is not None:
            self.classes[outer].nested.append(node)
        self.classes.setdefault(key, _Class(key)).spans.append(node)
        return key

    def enter_function(self, node, f: _Frame, name: str) -> _Frame:
        scope, owners = f.scope, frozenset()
        if self.spec.name == "go" and node.type == "method_declaration":
            recv, var = self.go_receiver(node)
            if recv:
                scope += (recv,)
            if var:
                owners = frozenset({var})
        fn = self.start_function(node, name, f.fn, scope, owners)
        if f.cls is not None:
            fn.cls = f.cls
        elif scope != f.scope:  # a Go method: its receiver type is its class
            fn.cls = self.add_class(scope, node, f)
        elif f.fn is not None:
            fn.cls = f.fn.cls
        if fn.cls is not None:
            c = self.classes[fn.cls]
            c.fns.append(fn)
            c.methods += f.cls is not None or scope != f.scope
        return _Frame(0, fn, scope + (name,), 0)

    def control_flow(self, node, f: _Frame, else_if: bool) -> _Frame:
        spec, t, fn = self.spec, node.type, f.fn
        child = _Frame(f.nesting, fn, f.scope, f.lam)
        if t in spec.if_nodes or t in spec.else_if_nodes:
            nested = not else_if and t not in spec.else_if_nodes
            self.structure(fn, f.nesting, ccn=1, nested=nested)
            child.nesting, child.chain = f.nesting + 1, f.nesting
            child.else_tokens = t in spec.if_nodes
        elif t in spec.branch_nodes:
            self.structure(fn, f.nesting, ccn=1, nested=True)
            child.nesting, child.chain = f.nesting + 1, f.nesting
        elif t in spec.switch_nodes:
            self.structure(fn, f.nesting, ccn=0, nested=True)
            child.nesting = f.nesting + 1
        elif t in spec.case_nodes:
            fn.ccn += not self.is_default_case(node)
        elif t in spec.else_nodes:
            child.nesting += self.enter_else(node, fn)
        elif t in spec.ccn_only_nodes:
            fn.ccn += 1
        elif t in spec.return_nodes:
            fn.exits += t != "jump_expression" or self._is_return_jump(node)
        elif t in spec.call_nodes:
            self.call(node, fn)
        return child

    @staticmethod
    def structure(fn: _Fn, nesting: int, ccn: int, nested: bool) -> None:
        """A control structure: CCN, cognitive (+ nesting if `nested`), nesting depth."""
        fn.ccn += ccn
        fn.cog += 1 + nesting if nested else 1
        fn.depth = max(fn.depth, nesting + 1)

    def enter_else(self, node, fn: _Fn) -> int:
        """Handle an else node. Returns the extra nesting for its children."""
        parent = node.parent
        if parent is not None and parent.type in self.spec.switch_nodes:
            return 0  # `else` arm of a case statement: like `default`, no increment
        inner = self.sole_if(node)
        if inner is not None:
            self.forced_else_if.add(inner.id)
            return 0
        fn.cog += 1
        return 1

    def child_items(self, node, f: _Frame) -> list:
        if f.chain is None:
            return [(c, f, False) for c in node.children]
        spec = self.spec
        chain = replace(f, nesting=f.chain)
        items, prev_else = [], False
        for c in node.children:
            frame, else_if = f, False
            if c.type in spec.else_nodes or c.type in spec.else_if_nodes:
                frame = chain
            elif f.else_tokens and prev_else and c.is_named:
                else_if = self.after_else_token(c, f)
                frame = chain if else_if is not None else f
                else_if = bool(else_if)
            if c.type not in spec.comment_nodes:  # a comment may sit between else and body
                prev_else = not c.is_named and c.type == "else"
            items.append((c, frame, else_if))
        return items

    def after_else_token(self, c, f: _Frame) -> bool | None:
        """Child `c` follows a bare `else` token (Java, Go, C#, Kotlin).

        Returns None for a plain else body, else whether `c` itself is the else-if.
        """
        inner = c if c.type in self.spec.if_nodes else self.sole_if(c)
        if inner is None:
            f.fn.cog += 1  # plain `else { ... }`
            return None
        if inner is not c:
            self.forced_else_if.add(inner.id)
        return inner is c

    def _is_return_jump(self, node) -> bool:
        first = node.children[0].type if node.child_count else ""
        return first.startswith("return") or first == "throw"

    def call(self, node, fn: _Fn) -> None:
        """Record a call for fan-out and check whether it is recursion."""
        callee = (node.child_by_field_name("function") or node.child_by_field_name("method")
                  or node.child_by_field_name("name"))
        if callee is None and node.named_child_count:
            callee = node.named_children[0]
        if callee is None:
            return
        # From the call's start to the callee's end, so Java/Ruby/PHP calls whose callee
        # field is only the method name still carry their receiver.
        text = node.text[:callee.end_byte - node.start_byte].decode("utf-8", "replace")
        text = "".join(text.split())
        fn.callees.add(_ARGS_RE.sub("()", text))
        if fn.recursive:
            return
        m = _CALLEE_RE.fullmatch(text)
        if m is None or m["name"] != fn.short:
            return
        if m["recv"] is None or m["recv"] in fn.owners:
            fn.recursive = True
            fn.cog += 1


def walk(tree, spec: LanguageSpec, total_lines: int) -> WalkResult:
    w = _Walker(spec, total_lines)
    w.run(tree.root_node)

    prefix = [0] * (total_lines + 1)
    for i, v in enumerate(w.code_rows):
        prefix[i + 1] = prefix[i] + v

    def sloc(node) -> int:
        s, e = node.start_point[0], min(node.end_point[0], total_lines - 1)
        return prefix[e + 1] - prefix[s]

    functions = []
    for fn, qual in w.fns:
        own = sloc(fn.node) - sum(sloc(ch.node) for ch in fn.children)
        functions.append(FunctionMetrics(
            name=qual,
            start_line=fn.node.start_point[0] + 1,
            end_line=fn.node.end_point[0] + 1,
            sloc=max(own, 0),
            ccn=fn.ccn,
            cognitive=fn.cog,
            nesting=fn.depth,
            params=fn.params,
            exits=fn.exits,
            closure_depth=fn.closure,
            condition_ops=fn.condition_ops,
            fan_out=len(fn.callees),
            unreachable=fn.unreachable,
        ))
    classes = []
    for c in w.classes.values():
        if not c.methods:
            continue  # data-only classes, interfaces, empty impls
        own = sum(sloc(n) for n in c.spans) - sum(sloc(n) for n in c.nested)
        classes.append(ClassMetrics(
            name=".".join(c.key),
            start_line=min(n.start_point[0] for n in c.spans) + 1,
            end_line=max(n.end_point[0] for n in c.spans) + 1,
            sloc=max(own, 0),
            methods=c.methods,
            wmc=sum(fn.ccn for fn in c.fns),
        ))
    return WalkResult(
        functions=functions,
        code_rows=w.code_rows,
        comment_rows=w.comment_rows,
        comments=w.comments,
        import_count=w.imports,
        line_tokens=w.line_tokens,
        classes=classes,
    )
