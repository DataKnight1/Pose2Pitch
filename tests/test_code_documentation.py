"""Every module, class and function has a docstring (docs/spec/13_ENGINEERING_STANDARDS.md).

ruff's pydocstyle rules check public names only; this test also covers private and
nested functions. The one exception is pytest test functions (`test_*` in tests/),
whose names state the behaviour they check.
"""

import ast
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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
    files = subprocess.run(["git", "-C", str(ROOT), "ls-files", "*.py"], capture_output=True, text=True, check=True)
    missing = [item for rel in files.stdout.split() for item in undocumented(ROOT / rel, rel)]
    assert not missing, "missing docstrings:\n" + "\n".join(missing)
