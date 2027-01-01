"""Gabarits : un commentaire {# … #} de Django tient sur une ligne (sur deux, il s'affiche) ;
aucune vue ne passe un nom que le menu de base.html masque."""

import ast
import re
from pathlib import Path

import pytest
from django.template import Context, Template
from django.utils import translation

APPS = Path(__file__).resolve().parents[2] / "apps"
BASE = APPS / "core" / "templates" / "base.html"


def test_template_comments_stay_on_one_line():
    # Trouvé le 18.12.2026 (partie C2) : un commentaire sur deux lignes s'affichait sur la fiche
    # du technicien. Les commentaires longs passent par {% comment %} … {% endcomment %}.
    templates = sorted(APPS.rglob("templates/**/*.html"))
    assert templates
    broken = [
        f"{path.relative_to(APPS.parent)}:{number}"
        for path in templates
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if line.count("{#") > line.count("#}")
    ]
    assert not broken, broken


@pytest.mark.parametrize(
    ("count", "written"),
    [
        (0, "0 article local"),
        (1, "1 article local"),
        ("1", "1 article local"),
        (1.5, "1.5 article local"),
        (2, "2 articles locaux"),
        (1200, "1200 articles locaux"),
    ],
)
def test_the_plural_begins_at_two(count, written):
    # Recette, P50-11 (D-770) : Django écrit « 0 articles » ; le français, « 0 article ». Le filtre
    # de l'application remplace le sien dans tous les gabarits, sans rien charger.
    page = Template('{{ n }} article{{ n|pluralize }} loc{{ n|pluralize:"al,aux" }}')
    with translation.override(None):
        assert page.render(Context({"n": count})) == written


def test_the_plural_of_a_list_follows_its_length():
    page = Template("ligne{{ rows|pluralize }}")
    assert [page.render(Context({"rows": rows})) for rows in ([], ["a"], ["a", "b"], None)] == [
        "ligne",
        "ligne",
        "lignes",
        "ligne",
    ]


def _with_included(path: Path, text: str) -> str:
    """Le texte d'un formulaire, avec celui des gabarits qu'il inclut."""
    for name in re.findall(r'{% include "([^"]+)"', text):
        [part] = APPS.glob(f"*/templates/{name}")
        content = part.read_text(encoding="utf-8")
        text += content if part == path else _with_included(part, content)
    return text


def test_each_form_sent_by_htmx_can_say_that_the_send_failed():
    # D-911 : sans « data-send-error », core/field.js n'a pas où écrire : réseau coupé ou serveur
    # en panne, l'envoi raté ne disait rien (l'acompte d'un chantier).
    boosted = re.compile(r'hx-boost="true"|hx-post=|worksites/_boosted\.html')
    checked, silent = 0, []
    for path in sorted(APPS.rglob("templates/**/*.html")):
        text = path.read_text(encoding="utf-8")
        for form in re.finditer(r"<form\b.*?</form>", text, re.DOTALL):
            head = form[0].split("\n", 1)[0]
            if 'method="post"' not in head or not boosted.search(head):
                continue
            checked += 1
            if "data-send-error" not in _with_included(path, form[0]):
                silent.append(f"{path.relative_to(APPS.parent)}: {head[:80]}")
    assert checked > 10
    assert not silent, silent


def test_a_file_size_is_written_the_same_way_everywhere():
    # R52-7, D-697 : « Kio » et « Mio » viennent du filtre de Django ; la seule écriture d'une
    # taille est « |file_size » dans les pages, et la même règle dans les scripts.
    pages = [*APPS.rglob("templates/**/*.html"), *APPS.rglob("static/**/*.js")]
    assert pages
    refused = re.compile(r"\bKio\b|\bMio\b|filesizeformat")
    found = [
        f"{path.relative_to(APPS.parent)}:{number}"
        for path in sorted(pages)
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if refused.search(line)
    ]
    assert not found, found


def _names_around_content() -> set[str]:
    """Noms que base.html pose avant le bloc « content » ({% with x=… %}, {% … as x %})."""
    head = BASE.read_text(encoding="utf-8").split("{% block content %}")[0]
    with_names = re.findall(r"{%\s*with\s+(\w+)=", head)
    as_names = re.findall(r"\bas\s+(\w+)\s*%}", head)
    return set(with_names) | set(as_names)


def _context_keys(source: str) -> list[tuple[int, object]]:
    """Clés écrites en clair : {"x": …}, context["x"] = …, .update(x=…), .setdefault("x", …)."""
    keys: list[tuple[int, object]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Dict):
            keys += [(key.lineno, key.value) for key in node.keys if isinstance(key, ast.Constant)]
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
            if isinstance(node.slice, ast.Constant):
                keys.append((node.lineno, node.slice.value))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in {"update", "setdefault"}:
                keys += [(node.lineno, word.arg) for word in node.keywords if word.arg]
            if (
                node.func.attr == "setdefault"
                and node.args
                and isinstance(node.args[0], ast.Constant)
            ):
                keys.append((node.lineno, node.args[0].value))
    return keys


def test_no_view_passes_a_name_hidden_by_the_menu():
    # Trouvé le 18.12.2026 : base.html entoure la page de {% with current=… %} (le menu) ; la
    # clé « current » d'une vue y était masquée (« Occupant actuel : , depuis le . »).
    hidden = _names_around_content()
    assert {"current", "section"} <= hidden
    assert (1, "current") in _context_keys('render(request, "x.html", {"current": 1})')
    views = sorted(APPS.rglob("views*.py"))
    assert views
    clashes = [
        f"{path.relative_to(APPS.parent)}:{line} « {key} »"
        for path in views
        for line, key in _context_keys(path.read_text(encoding="utf-8"))
        if key in hidden
    ]
    assert not clashes, clashes
