"""Règles communes à toutes les feuilles de style du projet (D-607).

Un survol n'existe qu'avec un vrai pointeur : l'iPhone garde l'état « :hover » du dernier élément
touché, et une rangée ou un bouton restait allumé sans raison (I-F4). Une flèche « ouvrir » a la
même taille dans toutes les listes (T-A34).
"""

import re
from pathlib import Path

import pytest

APPS = Path(__file__).resolve().parents[2] / "apps"
# Sans la feuille de Leaflet, livrée telle quelle avec la bibliothèque de la carte.
SHEETS = sorted(
    sheet for sheet in APPS.glob("*/static/**/*.css") if "leaflet" not in sheet.parent.parts
)


def _site_css() -> str:
    return (APPS / "core" / "static" / "core" / "site.css").read_text(encoding="utf-8")


def _without_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _hovers_outside(css: str) -> list[str]:
    """Sélecteurs « :hover » écrits hors d'un « @media (hover: hover) »."""
    css = _without_comments(css)
    around, start, found = [], 0, []
    for place, sign in enumerate(css):
        if sign == "{":
            head = " ".join(css[start:place].split())
            pointed = [outer for outer in around if outer.startswith("@media")]
            if ":hover" in head and not any("(hover: hover)" in outer for outer in pointed):
                found.append(head)
            around.append(head)
        elif sign == "}":
            around.pop()
        if sign in "{};":
            start = place + 1
    return found


def test_every_sheet_of_the_project_is_checked():
    assert {"site.css", "fleet.css"} <= {sheet.name for sheet in SHEETS}


@pytest.mark.parametrize("sheet", SHEETS, ids=lambda sheet: sheet.name)
def test_a_hover_needs_a_real_pointer(sheet):
    assert _hovers_outside(sheet.read_text(encoding="utf-8")) == []


def test_the_check_sees_a_hover_outside():
    css = """
    .a:hover { color: red; }
    @media (min-width: 64rem) { .b { color: red; } .b:hover, .b:focus { color: red; } }
    @media (hover: hover) { .c:hover { color: red; } }
    @media (min-width: 64rem) { @media (hover: hover) { .d:hover { color: red; } } }
    /* .e:hover { color: red; } */
    """
    assert _hovers_outside(css) == [".a:hover", ".b:hover, .b:focus"]


@pytest.mark.parametrize("sheet", SHEETS, ids=lambda sheet: sheet.name)
def test_an_opening_arrow_has_one_size(sheet):
    """« contain » : la flèche remplit une boîte qui a déjà cette taille."""
    css = _without_comments(sheet.read_text(encoding="utf-8"))
    drawn = re.findall(r"[^{};]*var\(--chevron\)[^{};]*", css)
    assert [
        " ".join(rule.split())
        for rule in drawn
        if "var(--chevron-size)" not in rule and "contain" not in rule
    ] == []


# Mots écrits par la feuille de style qui ne servent qu'à l'écran.
SCREEN_WORDS = (
    ".tbl-export-more > summary::after",
    ".tbl-filters .tbl-check::before",
    ".picked-item--refused::after",  # une photo refusée, avant l'envoi (D-682)
)


def test_the_paper_drops_the_icons_and_keeps_the_words():
    """À l'impression, la place d'une icône part avec elle (R38-8) : une seule règle, pour toutes
    les pages. Un pseudo-élément qui écrit un mot (« · », le nom d'une colonne) y échappe."""
    css = _without_comments(_site_css())
    printed = css[css.index("@media print {\n  :root {") :]
    [kept] = re.findall(
        r":not\(([^)]*)\)::before, :not\(\1\)::after { content: none !important; }", printed
    )
    kept = [name.strip() for name in kept.split(",")]
    lost = []
    for selectors, body in re.findall(r"([^{}]+){([^{}]*)}", css):
        written = re.search(r"(?<![-\w])content:\s*([^;!]+)", body)
        if not written or written.group(1).strip() in ('""', "none", "normal"):
            continue
        for selector in " ".join(selectors.split()).split(", "):
            subject = selector.split("::")[0].split(" ")[-1]
            names = re.findall(r"^[a-z]+|\.[\w-]+", subject)
            if "::" in selector and not set(names) & set(kept) and selector not in SCREEN_WORDS:
                lost.append(selector)
    assert lost == []
