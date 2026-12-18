"""Frontières entre apps : les dépendances vont dans un seul sens (plan.md, Structure Decision).

core ← accounts ← directory ← interventions ← staff ← exports : une app n'importe jamais une
app qui dépend d'elle ; intake (bons reçus) s'appuie sur interventions, à côté de staff et
d'exports, sans lien avec eux. Exceptions, par le nom des routes seulement : les boutons
d'export de la vue de suivi et de la fiche d'une intervention nomment les trois routes
d'``exports`` (L5) ; le menu, les rubriques, les pages d'un compte, le profil et l'avis du
planning mènent aux pages des employés (lot F4, STAFF_LINKS). Rien d'autre.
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
        "apps.staff",
        "apps.exports",
        "apps.intake",
    ),
    "accounts": (
        "apps.directory",
        "apps.interventions",
        "apps.staff",
        "apps.exports",
        "apps.intake",
    ),
    "directory": ("apps.interventions", "apps.staff", "apps.exports", "apps.intake"),
    "interventions": ("apps.staff", "apps.exports", "apps.intake"),
    # Employés, congés et jours fériés (lot F4) : lit le planning ; le planning reçoit ses jours
    # fermés par apps/interventions/closures.py et son garde-fou par absences.py, sans l'importer.
    "staff": ("apps.exports", "apps.intake"),
    # Dernière couche (L5) : elle lit les autres apps et aucune ne l'importe ; seuls deux
    # gabarits d'interventions nomment ses routes (EXPORT_BUTTONS, test ci-dessous).
    "exports": ("apps.intake",),
    # Bons reçus (spec 009) : dernière couche aussi, à côté des exports ; seuls le menu
    # (base.html) et les rubriques (apps/core/sections.py) nomment ses routes.
    "intake": ("apps.exports", "apps.staff"),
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

# Liens des couches inférieures vers les pages des employés (lot F4) : seuls endroits où elles
# nomment les routes de ``staff``. Un renommage casserait ces pages : ce test le montre.
LOWER_APPS = ("core", "accounts", "directory", "interventions")
STAFF_LINKS = {
    "accounts/templates/accounts/account_create.html": ["staff:list"],
    "accounts/templates/accounts/account_detail.html": ["staff:detail"],
    "accounts/templates/accounts/profile.html": ["staff:my_leave"],
    "accounts/views_manage.py": ["staff:detail", "staff:list"],
    "core/sections.py": [
        "staff:closure_add",
        "staff:closure_remove",
        "staff:holidays",
        "staff:list",  # « Employés » de l'« Accès rapide » du téléphone (D-119), comme le menu
        "staff:my_leave",
        "staff:my_leave_cancel",
        "staff:my_leave_new",
    ],
    "core/templates/base.html": ["staff:list"],
    "interventions/templates/interventions/planning/_holidays_notice.html": ["staff:holidays"],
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
    assert _named(sorted(set(FORBIDDEN) - {"exports"}), r"exports:\w+") == EXPORT_BUTTONS


def _named(apps, pattern) -> dict:
    """Routes nommées (motif ``pattern``) par fichier .py ou .html des apps données."""
    named = {}
    for app in apps:
        for path in sorted((APPS / app).rglob("*")):
            if path.suffix in {".py", ".html"}:
                found = sorted(set(re.findall(pattern, path.read_text(encoding="utf-8"))))
                if found:
                    named[path.relative_to(APPS).as_posix()] = found
    return named


def test_lower_apps_name_only_these_staff_routes():
    """Le planning, les comptes et le socle ne connaissent les employés que par ces liens."""
    assert _named(LOWER_APPS, r"staff:\w+") == STAFF_LINKS
