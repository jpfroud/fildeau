"""Frontières entre apps : le socle (apps.core) ne dépend d'aucune app métier."""

import ast
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent / "apps" / "core"
FORBIDDEN_PREFIXES = ("apps.accounts",)


def _imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module


def test_core_does_not_import_business_apps():
    offenders = [
        f"{path.relative_to(CORE.parent.parent)} → {name}"
        for path in CORE.rglob("*.py")
        for name in _imports(path)
        if name.startswith(FORBIDDEN_PREFIXES)
    ]
    assert offenders == []
