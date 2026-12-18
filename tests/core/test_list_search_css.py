"""Recherche des listes au bureau : le texte d'aide tient entier (D-200).

La largeur d'un texte dépend des polices du poste et la CI n'a pas Segoe UI : la mesure se fait
au kit du look (Chromium et Segoe UI, comme les postes Windows). Le 18.12.2026, à 1152 px (barre
des « Demandes » sur une ligne, D-175), la recherche y passait de 242 à 280 px et son texte
d'aide de 180 px gardait 44 px de marge. Ces tests gardent les trois règles qui lui donnent
cette place.
"""

import re
from pathlib import Path

SITE_CSS = Path(__file__).resolve().parents[2] / "apps" / "core" / "static" / "core" / "site.css"


def _rule(selector: str) -> str:
    """Déclarations des règles dont le sélecteur est exactement celui-ci (commentaires ôtés)."""
    css = re.sub(r"/\*.*?\*/", "", SITE_CSS.read_text(encoding="utf-8"), flags=re.S)
    found = re.findall(rf"(?:^|[}}\s]){re.escape(selector)}\s*\{{([^}}]*)\}}", css)
    assert found, selector
    return " ".join(found)


def _em_padding(rule: str) -> float:
    """Marge intérieure de côté rapportée à la taille du texte."""
    padding = float(re.search(r"padding:\s*0\s+([\d.]+)rem", rule).group(1))
    size = float(re.search(r"font-size:\s*([\d.]+)rem", rule).group(1))
    return padding / size


def test_the_hidden_clear_button_leaves_its_room_to_the_hint():
    # Chrome garde la place de sa croix d'effacement, même invisible : « Rechercher une
    # demande… » perdait ses points de suspension (14 px de moins).
    selector = '.list-search input[type="search"]:placeholder-shown::-webkit-search-cancel-button'
    assert re.search(r"display:\s*none", _rule(selector))


def test_a_hint_that_still_does_not_fit_ends_with_an_ellipsis():
    # Autre police, autre système : des points de suspension, comme la recherche du haut (D-149).
    assert re.search(r"text-overflow:\s*ellipsis", _rule('.list-search input[type="search"]'))


def test_list_bar_tabs_follow_the_mockup_switch():
    # Sélecteur « Semaine / Mois / Aujourd'hui » de la maquette s1-13 : 0,5 rem de côté pour un
    # texte de 0,78 rem. À cette proportion, les quatre onglets de la barre des « Demandes »
    # laissent 38 px de plus à la recherche.
    switch = _rule(".dash-planning .segmented a, .dash-planning .today-link")
    tabs = _rule(".list-bar .tabs a")
    assert abs(_em_padding(tabs) - _em_padding(switch)) < 0.02
