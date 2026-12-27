#!/usr/bin/env python3
"""Static guard: backend modules must not reference undefined globals.

Two refactor regressions (a missing ``logger`` and a lock name lost when a
function moved to a new module) only surfaced at runtime, deep inside error
paths.  This AST scan catches that class of NameError before it ships.
"""
from __future__ import annotations

import ast
import builtins
import pathlib
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
ROOTS = [REPO / "backend", REPO / "backend" / "routes"]
ALLOWED = {"__file__", "__name__", "__doc__", "__package__", "__spec__", "__builtins__"}


def _undefined_names(source: str) -> list[str]:
    tree = ast.parse(source)
    defined = set(dir(builtins)) | ALLOWED
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            defined.add(node.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                defined.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.arg):
            defined.add(node.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            defined.add(node.name)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            defined.update(node.names)
        elif isinstance(node, ast.Lambda):
            for arg in node.args.args:
                defined.add(arg.arg)
        elif isinstance(node, ast.comprehension):
            for sub in ast.walk(node.target):
                if isinstance(sub, ast.Name):
                    defined.add(sub.id)
        elif isinstance(node, ast.MatchAs) and node.name:
            defined.add(node.name)
    return sorted({
        node.id for node in ast.walk(tree)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
        and node.id not in defined
    })


class TestBackendUndefinedNames(unittest.TestCase):
    def test_no_undefined_global_references(self):
        offenders = {}
        for root in ROOTS:
            for path in sorted(root.glob("*.py")):
                try:
                    source = path.read_text(encoding="utf-8")
                except OSError:
                    continue
                missing = _undefined_names(source)
                if missing:
                    offenders[str(path.relative_to(REPO))] = missing
        self.assertEqual(offenders, {})


if __name__ == "__main__":
    unittest.main()
