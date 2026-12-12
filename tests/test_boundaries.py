"""Frontières entre apps : les dépendances vont dans un seul sens (plan.md, Structure Decision).

core ← accounts ← directory ← interventions ← exports : une app n'importe jamais une app
qui dépend d'elle.
"""

import ast
from pathlib import Path

import pytest

APPS = Path(__file__).resolve().parent.parent / "apps"

FORBIDDEN = {
    "core": ("apps.accounts", "apps.directory", "apps.interventions", "apps.exports"),
    "accounts": ("apps.directory", "apps.interventions", "apps.exports"),
    "directory": ("apps.interventions", "apps.exports"),
    "interventions": ("apps.exports",),
    # Dernière couche (L5) : elle lit les autres apps, aucune ne dépend d'elle.
    "exports": (),
}


def _imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module


@pytest.mark.parametrize("app", sorted(FORBIDDEN))
def test_apps_do_not_import_the_apps_that_depend_on_them(app):
    root = APPS / app
    assert root.is_dir(), app
    offenders = [
        f"{path.relative_to(APPS.parent)} → {name}"
        for path in root.rglob("*.py")
        for name in _imports(path)
        if name.startswith(FORBIDDEN[app])
    ]
    assert offenders == []


def test_directory_does_not_even_name_intervention_routes():
    """Ni les vues ni les gabarits du répertoire n'appellent les routes des demandes.

    L'historique d'un lieu est fourni par l'app interventions (apps/directory/history.py).
    """
    for path in (APPS / "directory").rglob("*"):
        if path.suffix in {".py", ".html"}:
            assert "interventions:" not in path.read_text(encoding="utf-8"), path.name
