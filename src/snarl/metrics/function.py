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
from . import syntax as sx

# Scopes in class_nodes that are not classes: they name things but hold free functions.
NOT_CLASSES = frozenset({
    "namespace_definition", "namespace_declaration", "mod_item", "property_declaration",
})
# Ruby `class << self`: its methods belong to the enclosing class, named `Foo.a`.
SAME_CLASS = frozenset({"singleton_class"})
# C/C++ class heads that may be just a reference: `class Foo;`, `struct stat st;`.
C_CLASS_HEADS = frozenset({"class_specifier", "struct_specifier"})
_TEMPLATE_ARGS = re.compile(r"<[^<>]*>")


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
    # Import, package and namespace lines: the same in many files, so never duplication.
    boilerplate_rows: set[int] = field(default_factory=set)
    classes: list[ClassMetrics] = field(default_factory=list)


# Package / file-wide namespace declarations (a namespace with a body is real code).
HEADER_NODES = frozenset({
    "package_clause", "package_declaration", "package_header",
    "file_scoped_namespace_declaration", "namespace_definition",
})


class _Lines:
    """Per-line data for the file-level metrics: code rows, comment rows, tokens."""

    def __init__(self, total_lines: int):
        self.code_rows = bytearray(total_lines)
        self.comment_rows = bytearray(total_lines)
        self.comments: list[str] = []
        self.tokens: dict[int, list[bytes]] = {}
        self.boilerplate: set[int] = set()

    def mark_boilerplate(self, node) -> None:
        self.boilerplate.update(range(node.start_point[0], node.end_point[0] + 1))

    def code(self, node, in_fn: bool = True) -> None:
        sr, er = node.start_point[0], node.end_point[0]
        if node.end_byte <= node.start_byte:
            return  # zero-width (missing) node
        for r in range(sr, er + 1):
            self.code_rows[r] = 1
        # Inside functions, copied logic often differs only in its literals, so they are
        # normalized. Outside, the literals are the content (constants, settings, locale
        # tables): normalized, every such file would look like a copy of the others.
        literal = in_fn and sx.is_literal(node.type)
        self.tokens.setdefault(sr, []).append(b"$L" if literal else node.text)

    def comment(self, node) -> None:
        for r in range(node.start_point[0], node.end_point[0] + 1):
            self.comment_rows[r] = 1
        self.comments.append(sx.text(node))


class _Walker:
    def __init__(self, spec: LanguageSpec, total_lines: int):
        self.spec = spec
        self.lines = _Lines(total_lines)
        self.imports = 0
        self.fns: list[tuple[_Fn, str]] = []  # (fn, qualified name)
        self.classes: dict[tuple, _Class] = {}
        self.forced_else_if: set[int] = set()
        self.condition_ops: dict[int, int] = {}  # condition root id -> boolean operators

    # stack items are (node, frame, is_else_if); a frame describes where a node sits.
    def run(self, root) -> None:
        spec = self.spec
        stack = [(root, _Frame(), False)]
        while stack:
            node, frame, else_if = stack.pop()
            if node.type in spec.comment_nodes or sx.is_docstring(node, spec):
                self.lines.comment(node)
            elif node.child_count == 0:
                self.lines.code(node, frame.fn is not None)
                if frame.fn is not None and not node.is_named and node.type in spec.bool_ops:
                    self.bool_op(node, frame.fn)
            else:
                else_if = else_if or node.id in self.forced_else_if
                child = self.enter(node, frame, else_if)
                if child.fn is not None and node.type in sx.STATEMENT_LISTS:
                    child.fn.unreachable += sx.count_unreachable(node, spec)
                stack.extend(reversed(self.child_items(node, child)))

    def bool_op(self, op, fn: _Fn) -> None:
        """A boolean operator token: CCN, cognitive per run, size of its condition."""
        fn.ccn += 1
        if not sx.continues_sequence(op):
            fn.cog += 1
        if op.type in sx.NON_LOGICAL_OPS:
            return
        root = sx.condition_root(op.parent, self.spec).id
        count = self.condition_ops.get(root, 0) + 1
        self.condition_ops[root] = count
        fn.condition_ops = max(fn.condition_ops, count)

    def enter(self, node, f: _Frame, else_if: bool) -> _Frame:
        """Account for `node` and return the frame its children are visited in."""
        spec, t = self.spec, node.type
        if t in spec.import_nodes:
            self.imports += 1
            self.lines.mark_boilerplate(node)
        elif t in HEADER_NODES and node.child_by_field_name("body") is None:
            self.lines.mark_boilerplate(node)
        elif t == "call_expression" and sx.is_require(node):
            self.lines.mark_boilerplate(node)
        if t in spec.function_nodes and (not spec.body_required or sx.has_body(node)):
            return self.enter_function(node, f, sx.fn_name(node) or sx.lambda_name(node))
        if t in spec.lambda_nodes:
            if f.fn is None:
                return self.enter_function(node, f, sx.lambda_name(node))
            f.fn.closure = max(f.fn.closure, f.lam + 1)
            return _Frame(f.nesting + 1, f.fn, f.scope, f.lam + 1)
        if t in spec.class_nodes:
            if t in SAME_CLASS:
                return _Frame(f.nesting, f.fn, f.scope, f.lam, cls=f.cls)
            if t in C_CLASS_HEADS and node.child_by_field_name("body") is None:
                return _Frame(f.nesting, f.fn, f.scope, f.lam, cls=f.cls)  # not a definition
            name = sx.scope_name(node)
            scope = f.scope + (name,)
            if t in NOT_CLASSES:
                cls = f.cls
            else:  # unnamed classes must not merge: give each its own key
                key = scope if name != "<anonymous>" else f.scope + (
                    f"<anonymous:{node.start_point[0] + 1}>",)
                cls = self.add_class(key, node, f)
            return _Frame(f.nesting, f.fn, scope, f.lam, cls=cls)
        if f.fn is None:
            return _Frame(f.nesting, None, f.scope, f.lam, cls=f.cls)
        child = self.control_flow(node, f, else_if)
        child.cls = f.cls
        return child

    # ---- functions and classes --------------------------------------------------------
    def add_class(self, key: tuple, node, f: _Frame) -> tuple:
        outer = f.cls or (f.fn.cls if f.fn is not None else None)
        if outer is not None:
            self.classes[outer].nested.append(node)
        self.classes.setdefault(key, _Class(key)).spans.append(node)
        return key

    def enter_function(self, node, f: _Frame, name: str) -> _Frame:
        scope, owners, owner_class = f.scope, frozenset(), None
        if self.spec.name == "go" and node.type == "method_declaration":
            recv, var = sx.go_receiver(node)
            scope += (recv,) if recv else ()
            owners = frozenset({var}) if var else owners
            owner_class = scope if recv else None
        elif self.spec.name == "cpp" and f.cls is None and "::" in name:
            # `void Big::m1() {...}` outside the class body: a method of Big.
            qualifier = _TEMPLATE_ARGS.sub("", name).split("::")[:-1]
            owner_class = f.scope + tuple(qualifier) if all(qualifier) else None
        fn = _Fn(node=node, name=name, short=sx.short_name(name),
                 params=sx.count_params(node, self.spec),
                 owners=sx.SELF_RECEIVERS | owners | frozenset(scope[-1:]))
        self.fns.append((fn, ".".join(scope + (name,))))
        if f.fn is not None:
            f.fn.children.append(fn)
        self.assign_class(fn, node, f, owner_class)
        return _Frame(0, fn, scope + (name,), 0)

    def assign_class(self, fn: _Fn, node, f: _Frame, owner_class: tuple | None) -> None:
        """Attach `fn` to its class: as a method (in the class body, or defined outside it:
        a Go receiver, C++ `Big::m1`), or nested in a method, for WMC only."""
        if f.cls is not None:
            fn.cls = f.cls
        elif owner_class is not None:
            fn.cls = self.add_class(owner_class, node, f)
        elif f.fn is not None:
            fn.cls = f.fn.cls
        if fn.cls is not None:
            c = self.classes[fn.cls]
            c.fns.append(fn)
            c.methods += f.cls is not None or owner_class is not None

    # ---- control flow -----------------------------------------------------------------
    def control_flow(self, node, f: _Frame, else_if: bool) -> _Frame:
        spec, t, fn = self.spec, node.type, f.fn
        child = _Frame(f.nesting, fn, f.scope, f.lam)
        if t in spec.if_nodes or t in spec.else_if_nodes:
            nested = not else_if and t not in spec.else_if_nodes
            _structure(fn, f.nesting, ccn=1, nested=nested)
            child.nesting, child.chain = f.nesting + 1, f.nesting
            child.else_tokens = t in spec.if_nodes
        elif t in spec.branch_nodes:
            _structure(fn, f.nesting, ccn=1, nested=True)
            child.nesting, child.chain = f.nesting + 1, f.nesting
        elif t in spec.switch_nodes:
            _structure(fn, f.nesting, ccn=0, nested=True)
            child.nesting = f.nesting + 1
        elif t in spec.case_nodes:
            fn.ccn += not sx.is_default_case(node)
        elif t in spec.else_nodes:
            child.nesting += self.enter_else(node, fn)
        elif t in spec.ccn_only_nodes:
            fn.ccn += 1
        elif t in spec.return_nodes:
            fn.exits += t != "jump_expression" or sx.is_return_jump(node)
        elif t in spec.call_nodes:
            self.call(node, fn)
        return child

    def call(self, node, fn: _Fn) -> None:
        """Record a call for fan-out and check whether it is recursion."""
        callee = sx.callee_text(node)
        if callee is None:
            return
        fn.callees.add(sx.callee_key(callee))
        if not fn.recursive and sx.is_self_call(callee, fn.short, fn.owners):
            fn.recursive = True
            fn.cog += 1

    # ---- else chains ------------------------------------------------------------------
    def enter_else(self, node, fn: _Fn) -> int:
        """Handle an else node. Returns the extra nesting for its children."""
        parent = node.parent
        if parent is not None and parent.type in self.spec.switch_nodes:
            return 0  # `else` arm of a case statement: like `default`, no increment
        inner = sx.sole_if(node, self.spec)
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
        inner = c if c.type in self.spec.if_nodes else sx.sole_if(c, self.spec)
        if inner is None:
            f.fn.cog += 1  # plain `else { ... }`
            return None
        if inner is not c:
            self.forced_else_if.add(inner.id)
        return inner is c


def _structure(fn: _Fn, nesting: int, ccn: int, nested: bool) -> None:
    """A control structure: CCN, cognitive (+ nesting if `nested`), nesting depth."""
    fn.ccn += ccn
    fn.cog += 1 + nesting if nested else 1
    fn.depth = max(fn.depth, nesting + 1)


def walk(tree, spec: LanguageSpec, total_lines: int) -> WalkResult:
    w = _Walker(spec, total_lines)
    w.run(tree.root_node)

    prefix = [0] * (total_lines + 1)
    for i, v in enumerate(w.lines.code_rows):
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
        code_rows=w.lines.code_rows,
        comment_rows=w.lines.comment_rows,
        comments=w.lines.comments,
        import_count=w.imports,
        line_tokens=w.lines.tokens,
        boilerplate_rows=w.lines.boilerplate,
        classes=classes,
    )
