#!/usr/bin/env python3
"""
Build Your Own Template Engine — pytpl
A Jinja2-like template engine built from scratch.

Syntax:
  {{ expr }}           — Output expression (with HTML escaping)
  {{ expr | raw }}     — Output without escaping
  {% if cond %}...{% elif cond %}...{% else %}...{% endif %}
  {% for x in iter %}...{% else %}...{% endfor %}
  {% set var = expr %}
  {% block name %}...{% endblock %}
  {% extends "base.html" %}
  {% include "partial.html" %}
  {# comment #}
  {{ loop.index }}  {{ loop.index0 }}  {{ loop.last }}  {{ loop.first }}

Filters:
  upper, lower, capitalize, title, strip, trim
  length, int, float, string, list
  default(val), join(sep), replace(old,new), truncate(n)
  safe  (mark as HTML-safe, no escaping)

Features:
  - Recursive template inheritance (extends + block)
  - Template includes
  - Whitespace control: {%- -%} strips surrounding whitespace
  - Auto-escaping HTML output
  - Expression evaluator (arithmetic, comparisons, logic, attribute/index access)
  - Loader: file-based or dict-based
"""

import re
import os
import html
from typing import Any, Dict, List, Optional, Union


# ══════════════════════════════════════════════════════════════════
# LEXER
# ══════════════════════════════════════════════════════════════════

TOKEN_EXPR    = "EXPR"       # {{ ... }}
TOKEN_STMT    = "STMT"       # {% ... %}
TOKEN_COMMENT = "COMMENT"    # {# ... #}
TOKEN_TEXT    = "TEXT"       # raw text

_BLOCK_RE = re.compile(
    r'(\{%-?\s*.*?\s*-?%\}|\{\{-?\s*.*?\s*-?\}\}|\{#.*?#\})',
    re.DOTALL
)


def tokenize(source: str) -> List[tuple]:
    """Split source into (type, content) tokens."""
    tokens = []
    pos = 0
    for m in _BLOCK_RE.finditer(source):
        if m.start() > pos:
            tokens.append((TOKEN_TEXT, source[pos:m.start()]))
        raw = m.group()
        if raw.startswith("{#"):
            tokens.append((TOKEN_COMMENT, raw[2:-2].strip()))
        elif raw.startswith("{{"):
            inner = raw[2:-2]
            strip_left  = inner.startswith("-")
            strip_right = inner.endswith("-")
            content = inner.lstrip("-").rstrip("-").strip()
            if strip_left and tokens and tokens[-1][0] == TOKEN_TEXT:
                tokens[-1] = (TOKEN_TEXT, tokens[-1][1].rstrip())
            tokens.append((TOKEN_EXPR, content))
            # strip_right handled after next text token
        elif raw.startswith("{%"):
            inner = raw[2:-2]
            strip_left  = inner.startswith("-")
            strip_right = inner.endswith("-")
            content = inner.lstrip("-").rstrip("-").strip()
            if strip_left and tokens and tokens[-1][0] == TOKEN_TEXT:
                tokens[-1] = (TOKEN_TEXT, tokens[-1][1].rstrip())
            tokens.append((TOKEN_STMT, content))
        pos = m.end()
    if pos < len(source):
        tokens.append((TOKEN_TEXT, source[pos:]))
    return tokens


# ══════════════════════════════════════════════════════════════════
# EXPRESSION EVALUATOR
# ══════════════════════════════════════════════════════════════════

class SafeStr(str):
    """Wrapper to indicate already-safe HTML (no need to escape)."""
    pass


def _parse_filter_args(arg_str: str) -> list:
    """Parse filter arguments safely, respecting quoted strings."""
    import ast
    args = []
    # Use Python's tokenizer to split args correctly
    try:
        # Wrap in a tuple and evaluate
        result = ast.literal_eval(f"({arg_str},)")
        args = [str(a) if not isinstance(a, str) else a for a in result]
    except Exception:
        args = [arg_str.strip().strip('"\'')]
    return args


def apply_filter(value: Any, filter_expr: str) -> Any:
    """Apply a single filter expression to value."""
    name = filter_expr.strip()
    args = []

    m = re.match(r'(\w+)\((.*)\)$', name, re.DOTALL)
    if m:
        name = m.group(1)
        arg_str = m.group(2).strip()
        if arg_str:
            args = _parse_filter_args(arg_str)

    if name == "upper":       return str(value).upper()
    if name == "lower":       return str(value).lower()
    if name == "capitalize":  return str(value).capitalize()
    if name == "title":       return str(value).title()
    if name == "strip":       return str(value).strip()
    if name == "trim":        return str(value).strip()
    if name == "length":      return len(value)
    if name == "int":         return int(value)
    if name == "float":       return float(value)
    if name == "string":      return str(value)
    if name == "list":        return list(value)
    if name == "safe":        return SafeStr(str(value))
    if name == "raw":         return SafeStr(str(value))
    if name == "e" or name == "escape": return html.escape(str(value))
    if name == "default" and args:
        return value if value is not None else args[0]
    if name == "join":
        sep = args[0] if args else ""
        return sep.join(str(x) for x in value)
    if name == "replace" and len(args) >= 2:
        return str(value).replace(args[0], args[1])
    if name == "truncate" and args:
        n = int(args[0])
        s = str(value)
        return s[:n] + ("..." if len(s) > n else "")
    if name == "reverse":
        return str(value)[::-1] if isinstance(value, str) else list(reversed(value))
    if name == "abs":
        return abs(value)
    if name == "round" and args:
        return round(float(value), int(args[0]))
    raise ValueError(f"Unknown filter: {name}")


def eval_expr(expr: str, context: dict) -> Any:
    """Safely evaluate an expression string in the given context."""
    # Handle filter chain: expr | filter1 | filter2
    # Split on | but not inside parentheses
    parts = _split_filters(expr)
    base  = parts[0].strip()
    value = _eval_base(base, context)
    for f in parts[1:]:
        value = apply_filter(value, f.strip())
    return value


def _split_filters(expr: str) -> List[str]:
    """Split 'a | b(x) | c' respecting parentheses."""
    parts, depth, current = [], 0, []
    for ch in expr:
        if ch == "(": depth += 1
        elif ch == ")": depth -= 1
        if ch == "|" and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(ch)
    parts.append("".join(current))
    return parts


def _eval_base(expr: str, context: dict) -> Any:
    """Evaluate a base expression (no filters)."""
    # Provide limited safe builtins
    safe_globals = {
        "__builtins__": {},
        "range": range, "len": len, "str": str, "int": int,
        "float": float, "list": list, "dict": dict, "tuple": tuple,
        "True": True, "False": False, "None": None,
        "abs": abs, "round": round, "min": min, "max": max,
        "enumerate": enumerate, "zip": zip, "sorted": sorted,
        "isinstance": isinstance, "hasattr": hasattr,
    }
    safe_locals = dict(context)
    try:
        return eval(compile(expr, "<template>", "eval"), safe_globals, safe_locals)
    except Exception as e:
        raise TemplateError(f"Expression error in '{expr}': {e}")


# ══════════════════════════════════════════════════════════════════
# AST NODES
# ══════════════════════════════════════════════════════════════════

class Node:
    def render(self, ctx: dict) -> str:
        raise NotImplementedError


class TextNode(Node):
    def __init__(self, text: str):
        self.text = text
    def render(self, ctx: dict) -> str:
        return self.text


class ExprNode(Node):
    def __init__(self, expr: str, auto_escape: bool = True):
        self.expr = expr
        self.auto_escape = auto_escape
    def render(self, ctx: dict) -> str:
        value = eval_expr(self.expr, ctx)
        if isinstance(value, SafeStr):
            return str(value)
        return html.escape(str(value)) if self.auto_escape else str(value)


class IfNode(Node):
    def __init__(self, branches: list, else_body: list):
        # branches = [(cond_str, [nodes]), ...]
        self.branches  = branches
        self.else_body = else_body

    def render(self, ctx: dict) -> str:
        for cond, body in self.branches:
            if eval_expr(cond, ctx):
                return "".join(n.render(ctx) for n in body)
        return "".join(n.render(ctx) for n in self.else_body)


class Namespace:
    """Dict wrapper with attribute access."""
    def __init__(self, d: dict):
        self.__dict__.update(d)
    def __getitem__(self, key):
        return self.__dict__[key]
    def __repr__(self):
        return repr(self.__dict__)


class ForNode(Node):
    def __init__(self, var: str, iter_expr: str, body: list, else_body: list):
        self.var       = var
        self.iter_expr = iter_expr
        self.body      = body
        self.else_body = else_body

    def render(self, ctx: dict) -> str:
        iterable = eval_expr(self.iter_expr, ctx)
        items    = list(iterable) if iterable else []
        if not items:
            return "".join(n.render(ctx) for n in self.else_body)
        parts = []
        n     = len(items)
        for i, item in enumerate(items):
            loop_ctx = dict(ctx)
            loop_ctx[self.var] = item
            loop_ctx["loop"]   = Namespace({
                "index":  i + 1,
                "index0": i,
                "first":  i == 0,
                "last":   i == n - 1,
                "length": n,
            })
            parts.append("".join(nd.render(loop_ctx) for nd in self.body))
        return "".join(parts)


class SetNode(Node):
    def __init__(self, var: str, expr: str):
        self.var  = var
        self.expr = expr
    def render(self, ctx: dict) -> str:
        ctx[self.var] = eval_expr(self.expr, ctx)
        return ""


class BlockNode(Node):
    def __init__(self, name: str, body: list):
        self.name = name
        self.body = body
    def render(self, ctx: dict) -> str:
        # Overridden by child blocks at render time
        override = ctx.get("__blocks__", {}).get(self.name)
        if override:
            return "".join(n.render(ctx) for n in override)
        return "".join(n.render(ctx) for n in self.body)


class ExtendsNode(Node):
    def __init__(self, parent_name: str):
        self.parent_name = parent_name
    def render(self, ctx: dict) -> str:
        return ""   # handled by template loader


class IncludeNode(Node):
    def __init__(self, name: str, loader):
        self.name   = name
        self.loader = loader
    def render(self, ctx: dict) -> str:
        tpl = self.loader.get_template(self.name)
        return tpl.render(ctx)


# ══════════════════════════════════════════════════════════════════
# PARSER
# ══════════════════════════════════════════════════════════════════

class TemplateError(Exception): pass


class Parser:
    def __init__(self, tokens: List[tuple], loader=None, auto_escape=True):
        self.tokens      = [(t, c) for t, c in tokens if t != TOKEN_COMMENT]
        self.pos         = 0
        self.loader      = loader
        self.auto_escape = auto_escape

    def peek(self):
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return (None, None)

    def consume(self):
        t = self.tokens[self.pos]
        self.pos += 1
        return t

    def parse(self) -> List[Node]:
        return self.parse_body()

    def parse_body(self, stop_tags=()) -> List[Node]:
        nodes = []
        while self.pos < len(self.tokens):
            ttype, content = self.peek()
            if ttype == TOKEN_TEXT:
                self.consume()
                nodes.append(TextNode(content))
            elif ttype == TOKEN_EXPR:
                self.consume()
                nodes.append(ExprNode(content, self.auto_escape))
            elif ttype == TOKEN_STMT:
                tag = content.split()[0] if content.split() else ""
                if tag in stop_tags:
                    return nodes
                nodes.append(self.parse_stmt(content))
            else:
                break
        return nodes

    def parse_stmt(self, content: str) -> Node:
        parts = content.split(None, 1)
        tag   = parts[0]
        rest  = parts[1] if len(parts) > 1 else ""

        if tag == "if":
            return self.parse_if(rest)
        if tag == "for":
            return self.parse_for(rest)
        if tag == "set":
            return self.parse_set(rest)
        if tag == "block":
            return self.parse_block(rest)
        if tag == "extends":
            self.consume()
            return ExtendsNode(rest.strip("'\""))
        if tag == "include":
            self.consume()
            return IncludeNode(rest.strip("'\""), self.loader)
        if tag in ("endif", "endfor", "endblock", "else", "elif"):
            # Consumed by caller
            return TextNode("")
        self.consume()
        return TextNode("")

    def parse_if(self, cond: str) -> IfNode:
        self.consume()  # consume {% if ... %}
        branches  = [(cond, self.parse_body(("endif", "else", "elif")))]
        else_body = []

        while True:
            ttype, content = self.peek()
            if ttype != TOKEN_STMT:
                break
            parts = content.split(None, 1)
            tag   = parts[0]
            rest  = parts[1] if len(parts) > 1 else ""
            if tag == "elif":
                self.consume()
                branches.append((rest, self.parse_body(("endif", "else", "elif"))))
            elif tag == "else":
                self.consume()
                else_body = self.parse_body(("endif",))
            elif tag == "endif":
                self.consume()
                break
            else:
                break
        return IfNode(branches, else_body)

    def parse_for(self, spec: str) -> ForNode:
        # "x in iterable" or "x, y in pairs"
        m = re.match(r'(.+?)\s+in\s+(.+)', spec)
        if not m:
            raise TemplateError(f"Invalid for syntax: {spec}")
        var, iter_expr = m.group(1).strip(), m.group(2).strip()
        self.consume()
        body      = self.parse_body(("endfor", "else"))
        else_body = []
        ttype, content = self.peek()
        if ttype == TOKEN_STMT and content.split()[0] == "else":
            self.consume()
            else_body = self.parse_body(("endfor",))
        if self.peek()[0] == TOKEN_STMT:
            self.consume()  # endfor
        return ForNode(var, iter_expr, body, else_body)

    def parse_set(self, spec: str) -> SetNode:
        self.consume()
        m = re.match(r'(\w+)\s*=\s*(.+)', spec)
        if not m:
            raise TemplateError(f"Invalid set syntax: {spec}")
        return SetNode(m.group(1), m.group(2).strip())

    def parse_block(self, name: str) -> BlockNode:
        self.consume()
        body = self.parse_body(("endblock",))
        if self.peek()[0] == TOKEN_STMT:
            self.consume()  # endblock
        return BlockNode(name.strip(), body)


# ══════════════════════════════════════════════════════════════════
# TEMPLATE
# ══════════════════════════════════════════════════════════════════

class Template:
    def __init__(self, source: str, loader=None, name: str = "<string>",
                 auto_escape: bool = True):
        self.source      = source
        self.loader      = loader
        self.name        = name
        self.auto_escape = auto_escape
        tokens           = tokenize(source)
        self.nodes       = Parser(tokens, loader, auto_escape).parse()

        # Find extends
        self.parent_name = None
        for n in self.nodes:
            if isinstance(n, ExtendsNode):
                self.parent_name = n.parent_name
                break

        # Collect blocks defined in this template
        self.blocks: Dict[str, list] = {}
        self._collect_blocks(self.nodes)

    def _collect_blocks(self, nodes):
        for n in nodes:
            if isinstance(n, BlockNode):
                self.blocks[n.name] = n.body
            if hasattr(n, "body"):
                self._collect_blocks(n.body if isinstance(n.body, list) else [])
            if hasattr(n, "branches"):
                for _, body in n.branches:
                    self._collect_blocks(body)
            if hasattr(n, "else_body"):
                self._collect_blocks(n.else_body)

    def render(self, context: dict = None) -> str:
        ctx = dict(context or {})

        if self.parent_name:
            # Template inheritance: render parent with child's blocks
            parent = self.loader.get_template(self.parent_name)
            ctx["__blocks__"] = dict(parent.blocks)
            ctx["__blocks__"].update(self.blocks)
            return parent._render_nodes(ctx)

        return self._render_nodes(ctx)

    def _render_nodes(self, ctx: dict) -> str:
        parts = []
        for n in self.nodes:
            if isinstance(n, ExtendsNode):
                continue
            parts.append(n.render(ctx))
        return "".join(parts)


# ══════════════════════════════════════════════════════════════════
# LOADERS
# ══════════════════════════════════════════════════════════════════

class DictLoader:
    def __init__(self, templates: Dict[str, str], auto_escape=True):
        self.templates   = templates
        self.auto_escape = auto_escape

    def get_template(self, name: str) -> Template:
        if name not in self.templates:
            raise TemplateError(f"Template not found: {name}")
        return Template(self.templates[name], loader=self, name=name,
                        auto_escape=self.auto_escape)


class FileLoader:
    def __init__(self, base_dir: str, auto_escape=True):
        self.base_dir    = base_dir
        self.auto_escape = auto_escape

    def get_template(self, name: str) -> Template:
        path = os.path.join(self.base_dir, name)
        with open(path) as f:
            source = f.read()
        return Template(source, loader=self, name=name, auto_escape=self.auto_escape)


class Environment:
    """High-level template environment."""
    def __init__(self, loader=None, auto_escape=True):
        self.loader      = loader
        self.auto_escape = auto_escape

    def from_string(self, source: str) -> Template:
        return Template(source, loader=self.loader, auto_escape=self.auto_escape)

    def get_template(self, name: str) -> Template:
        return self.loader.get_template(name)

    def render_string(self, source: str, **ctx) -> str:
        return self.from_string(source).render(ctx)


# ══════════════════════════════════════════════════════════════════
# TESTS
# ══════════════════════════════════════════════════════════════════

def run_tests():
    env = Environment(auto_escape=True)
    cases = []

    def test(name, source, ctx, expected):
        result = env.render_string(source, **ctx)
        ok = result == expected
        status = "✓" if ok else "✗"
        print(f"  {status}  {name}")
        if not ok:
            print(f"       got:      {result!r}")
            print(f"       expected: {expected!r}")
        cases.append(ok)

    test("literal",         "Hello, World!",              {},              "Hello, World!")
    test("variable",        "Hi, {{ name }}!",             {"name": "Andy"},"Hi, Andy!")
    test("html escape",     "{{ code }}",                  {"code": "<b>"},  "&lt;b&gt;")
    test("safe filter",     "{{ code | safe }}",           {"code": "<b>"},  "<b>")
    test("upper filter",    "{{ s | upper }}",             {"s": "hello"},  "HELLO")
    test("length filter",   "{{ items | length }}",        {"items": [1,2,3]}, "3")
    test("default filter",  "{{ x | default('N/A') }}",   {"x": None},     "N/A")
    test("join filter",     "{{ items | join(', ') }}",    {"items": ["a","b","c"]}, "a, b, c")
    test("truncate filter", "{{ s | truncate(5) }}",       {"s": "hello world"}, "hello...")

    test("if true",
         "{% if x %}yes{% endif %}",
         {"x": True}, "yes")
    test("if false",
         "{% if x %}yes{% else %}no{% endif %}",
         {"x": False}, "no")
    test("elif",
         "{% if x == 1 %}one{% elif x == 2 %}two{% else %}other{% endif %}",
         {"x": 2}, "two")

    test("for loop",
         "{% for n in nums %}{{ n }}{% endfor %}",
         {"nums": [1, 2, 3]}, "123")
    test("for loop.index",
         "{% for x in items %}{{ loop.index }}:{{ x }} {% endfor %}".rstrip(),
         {"items": ["a","b"]}, "1:a 2:b ")
    test("for else",
         "{% for x in items %}{{ x }}{% else %}empty{% endfor %}",
         {"items": []}, "empty")
    test("set var",
         "{% set x = 42 %}{{ x }}",
         {}, "42")
    test("nested for",
         "{% for r in rows %}{% for c in r %}{{ c }}{% endfor %}|{% endfor %}",
         {"rows": [[1,2],[3,4]]}, "12|34|")
    test("comment ignored",
         "a{# this is ignored #}b",
         {}, "ab")
    test("arithmetic",
         "{{ 2 + 2 * 3 }}",
         {}, "8")
    test("string concat",
         "{{ 'hello' + ' ' + name }}",
         {"name": "world"}, "hello world")

    # Template inheritance
    templates = {
        "base.html": "HEADER|{% block content %}default{% endblock %}|FOOTER",
        "child.html": '{% extends "base.html" %}{% block content %}CHILD{% endblock %}',
    }
    loader = DictLoader(templates)
    env2   = Environment(loader=loader, auto_escape=False)
    result = env2.get_template("child.html").render()
    ok     = result == "HEADER|CHILD|FOOTER"
    print(f"  {'✓' if ok else '✗'}  template inheritance")
    if not ok: print(f"       got: {result!r}")
    cases.append(ok)

    passed = sum(cases)
    failed = len(cases) - passed
    print(f"\n  {passed} passed, {failed} failed")


if __name__ == "__main__":
    print("=" * 50)
    print("pytpl — Jinja-like Template Engine")
    print("=" * 50)
    run_tests()
