"""List modules, classes and public functions that have no docstring (tests and .venv skipped).

    python scripts/docstring_check.py

Private helpers (leading underscore) aren't listed. Use it after adding code: the
codebase documents every module and public function (see CLAUDE.md).
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def missing(path: Path) -> list[str]:
    """Names in `path` without a docstring ("<module>" for the module itself)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = [] if ast.get_docstring(tree) else ["<module>"]
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not node.name.startswith("_") \
                and not ast.get_docstring(node):
            out.append(node.name)
    return out


def main() -> int:
    """Print one line per file with gaps; exit code 1 if there are any."""
    found = False
    for path in sorted(ROOT.rglob("*.py")):
        if {".venv", "tests", "__pycache__"} & set(path.parts):
            continue
        names = missing(path)
        if names:
            found = True
            print(f"{path.relative_to(ROOT)}: {', '.join(names)}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
