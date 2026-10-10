"""Code documentation and layout rules that ruff does not cover (docs/spec/13_ENGINEERING_STANDARDS.md).

Python: every module, class and function has a docstring. ruff's pydocstyle rules check
public names only; this test also covers private and nested functions. The one
exception is pytest test functions (`test_*` in tests/), whose names state the
behaviour they check.

JavaScript (web/js, vendored code excluded): every named function, class and method is
preceded by a description comment, and code fits in 120 columns (string and template
literal text excluded). The rules live in `tools/js_style.py` (no Node tooling, ADR-0006).
"""

import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import js_style  # noqa: E402


def tracked(pattern: str) -> list[str]:
    """Repository-relative paths of tracked files matching a git pathspec."""
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", pattern], capture_output=True, text=True, check=True)
    return out.stdout.split()


def undocumented(path: Path, rel: str) -> list[str]:
    """Qualified names of the undocumented module, classes and functions in one file."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    missing = [f"{rel}: module"] if ast.get_docstring(tree) is None else []

    def walk(node: ast.AST, prefix: str) -> None:
        """Record undocumented definitions under `node`, recursing into nested ones."""
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = prefix + child.name
                is_test = rel.startswith("tests/") and child.name.startswith("test_") and "." not in name
                if ast.get_docstring(child) is None and not is_test:
                    missing.append(f"{rel}: {name}")
                walk(child, name + ".")
            else:  # definitions nested in `with`, `if`, `for` or `try` blocks
                walk(child, prefix)

    walk(tree, "")
    return missing


def test_every_module_class_and_function_has_a_docstring():
    missing = [item for rel in tracked("*.py") for item in undocumented(ROOT / rel, rel)]
    assert not missing, "missing docstrings:\n" + "\n".join(missing)


def test_every_javascript_function_has_a_description():
    missing = [f for f in js_style.findings() if "no description" in f]
    assert not missing, "JavaScript definitions without a description comment:\n" + "\n".join(missing)


def test_javascript_code_lines_fit_the_line_length():
    long_lines = [f for f in js_style.findings() if "columns" in f]
    assert not long_lines, "JavaScript code lines over the limit:\n" + "\n".join(long_lines)


def test_javascript_lexer_reproduces_the_source_and_reads_templates_and_regexes():
    src = "const a = `x ${f(`y ${b}`)} z`; // c\nconst r = /[`'\"]/g, d = a / 2;\n"
    tokens = js_style.lex(src)
    assert "".join(t.ws + t.text for t in tokens) == src
    assert [t.kind for t in tokens if t.kind in ("tmpl", "regex", "comment")] == [
        "tmpl", "tmpl", "tmpl", "tmpl", "comment", "regex"
    ]  # fmt: skip
    assert js_style.code_lengths("const s = `" + "<b>" * 60 + "`;") == [len("const s = ;")]
    assert js_style.undescribed("// ---- data ----\nfunction f() {}\n/** Doc. */\nfunction g() {}") == [(2, "f")]
