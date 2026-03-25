# pytpl — Build Your Own Template Engine

![Python](https://img.shields.io/badge/Python-3.8+-3776AB?style=flat&logo=python&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)
![Tests](https://img.shields.io/badge/tests-21%2F21-brightgreen)
![Build Your Own X](https://img.shields.io/badge/Build%20Your%20Own-Template%20Engine-blue)

A Jinja2-inspired template engine built from scratch — lexer, recursive-descent parser, AST, and renderer all hand-rolled. Supports template inheritance, filters, control flow, and safe auto-escaping.

## Supported Syntax

| Feature | Example |
|---------|---------|
| Variable output | `{{ name }}` |
| Filters | `{{ name\|upper }}`, `{{ items\|join(', ') }}` |
| If / elif / else | `{% if x > 0 %}...{% endif %}` |
| For loops | `{% for item in items %}{{ loop.index }}{% endfor %}` |
| Block / extends | `{% extends "base.html" %}` + `{% block content %}` |
| Include | `{% include "partial.html" %}` |
| Raw / comment | `{% raw %}...{% endraw %}`, `{# comment #}` |
| Auto-escape | `{{ html\|safe }}` vs automatic HTML escaping |

## Quick Start

```bash
python3 template_engine.py
```

```python
from template_engine import Environment, DictLoader

loader = DictLoader({
    "base.html": "<html>{% block body %}{% endblock %}</html>",
    "page.html": '{% extends "base.html" %}{% block body %}Hello, {{ name }}!{% endblock %}',
})

env = Environment(loader=loader)
t = env.get_template("page.html")
print(t.render(name="Andy"))
# <html>Hello, Andy!</html>
```

## Pipeline

```
Template string
    ↓  Lexer        — raw text → token stream (TEXT / EXPR / BLOCK / COMMENT)
    ↓  Parser       — recursive descent → AST (IfNode, ForNode, BlockNode, …)
    ↓  Renderer     — walk AST with context dict → output string
```

## What I Learned

- How template engines tokenize mixed text/code input with a state machine lexer
- Recursive descent parsing for nested block structures (if/for/block/extends)
- How template inheritance works: child blocks override parent block slots at render time
- Why auto-escaping requires a `SafeStr` wrapper to distinguish trusted vs untrusted output

---

> Built as part of the [Build Your Own X](https://github.com/codecrafters-io/build-your-own-x) curriculum.
