"""Frontières entre apps : les dépendances vont dans un seul sens (plan.md, Structure Decision).

core ← accounts ← directory ← interventions ← exports : une app n'importe jamais une app
qui dépend d'elle. Seule exception, dans les gabarits : les boutons d'export de la vue de suivi
et de la fiche d'une intervention nomment les trois routes d'``exports`` (L5), et rien d'autre.
"""

import ast
import re
from pathlib import Path

import pytest

APPS = Path(__file__).resolve().parent.parent / "apps"

FORBIDDEN = {
    "core": (
        "apps.accounts",
        "apps.directory",
        "apps.interventions",
        "apps.exports",
        "apps.intake",
    ),
    "accounts": ("apps.directory", "apps.interventions", "apps.exports", "apps.intake"),
    "directory": ("apps.interventions", "apps.exports", "apps.intake"),
    "interventions": ("apps.exports", "apps.intake"),
    # Dernière couche (L5) : elle lit les autres apps et aucune ne l'importe ; seuls deux
    # gabarits d'interventions nomment ses routes (EXPORT_BUTTONS, test ci-dessous).
    "exports": ("apps.intake",),
    # Bons reçus (spec 009) : dernière couche aussi, à côté des exports ; seuls le menu
    # (base.html) et les rubriques (apps/core/sections.py) nomment ses routes.
    "intake": ("apps.exports",),
}

# Les boutons d'export (L5, D-053, D-055) : seuls endroits où une autre app nomme les routes
# d'exports. Un renommage casserait ces deux pages : ce test et ceux des boutons le montrent.
EXPORT_BUTTONS = {
    "interventions/templates/interventions/billing/tracking.html": [
        "exports:list_csv",
        "exports:list_xlsx",
    ],
    "interventions/templates/interventions/detail.html": ["exports:report_pdf"],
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


def test_only_the_export_buttons_name_the_export_routes():
    """Aucune app n'importe ``exports`` ; seuls deux gabarits d'interventions nomment ses routes."""
    named = {}
    for app in sorted(set(FORBIDDEN) - {"exports"}):
        for path in sorted((APPS / app).rglob("*")):
            if path.suffix in {".py", ".html"}:
                found = sorted(set(re.findall(r"exports:\w+", path.read_text(encoding="utf-8"))))
                if found:
                    named[path.relative_to(APPS).as_posix()] = found
    assert named == EXPORT_BUTTONS
