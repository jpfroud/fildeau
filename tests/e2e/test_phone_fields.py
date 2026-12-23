"""Champs des listes au téléphone : assez grands pour Safari et pour le doigt (D-355).

Safari d'iOS agrandit la page quand on touche un champ écrit à moins de 16 px, et la page reste
agrandie après la saisie. Relevé du vrai Safari d'iOS (iPhone 17 Pro Max, 21.12.2026) : les
recherches des listes (demandes, bons reçus, documents, chantiers, adresse d'un entretien)
étaient écrites à 15 px, sur des barres de 40 px, sous les 44 px d'une cible au doigt. Mesures à
la taille du téléphone de JP et à celle du plus petit.
"""

import os

import pytest
from playwright.sync_api import Page

from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, _login

pytestmark = pytest.mark.e2e

PHONES = [
    pytest.param(
        "440",
        marks=pytest.mark.browser_context_args(viewport={"width": 440, "height": 956}),
    ),
    pytest.param(
        "320",
        marks=pytest.mark.browser_context_args(viewport={"width": 320, "height": 568}),
    ),
]

# Pages à recherche de chaque rôle (relevé du 21.12.2026) ; une recherche faite montre aussi
# « Effacer ».
PAGES = {
    "bureau.demo": [
        "/interventions/",
        "/interventions/?q=essai",
        "/bons/",
        "/documents/",
        "/chantiers/",
        "/entretiens/nouveau/",
    ],
    "technicien.demo": ["/documents/", "/chantiers/?q=essai"],
}

# Champs à saisir visibles du contenu : taille du texte et hauteur.
FIELDS = """() => [...document.querySelectorAll(
    'main input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=file]),'
    + ' main select, main textarea')]
  .filter((el) => el.getClientRects().length)
  .map((el) => ({
    field: el.name || el.id || el.type,
    type: el.type,
    size: parseFloat(getComputedStyle(el).fontSize),
    height: Math.round(el.getBoundingClientRect().height * 10) / 10,
  }))"""

# Place perdue à droite de la recherche d'une liste, jusqu'au bord du contenu de la page (ou de la
# carte qui la contient).
LOST = """() => [...document.querySelectorAll('main .list-search--bar')]
  .filter((bar) => bar.getClientRects().length)
  .map((bar) => {
    const box = bar.closest('main .card') || bar.closest('main');
    const edge = box.getBoundingClientRect().right - parseFloat(getComputedStyle(box).paddingRight);
    return Math.round(edge - bar.getBoundingClientRect().right);
  })"""

# Hauteur des « Effacer » visibles.
CLEARS = """() => [...document.querySelectorAll('main .list-search-clear')]
  .filter((el) => el.getClientRects().length)
  .map((el) => Math.round(el.getBoundingClientRect().height * 10) / 10)"""


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


@pytest.mark.parametrize("screen", PHONES)
@pytest.mark.parametrize("role", sorted(PAGES))
def test_fields_large_enough_for_safari_and_the_finger(page: Page, role: str, screen: str):
    """D-355 : aucun champ écrit sous 16 px (Safari agrandirait la page au toucher) ; les
    recherches et leur « Effacer » font au moins 44 px de haut, et la recherche d'une liste va
    jusqu'au bord des cartes (I-10)."""
    _login(page, role)
    found = []
    clears = 0
    for path in PAGES[role]:
        page.goto(f"{BASE_URL}{path}")
        fields = page.evaluate(FIELDS)
        assert fields, path
        for field in fields:
            if field["size"] < 16 or (field["type"] == "search" and field["height"] < 44):
                found.append((path, field))
        found += [(path, "place perdue", lost) for lost in page.evaluate(LOST) if lost > 1]
        for height in page.evaluate(CLEARS):
            clears += 1
            if height < 44:
                found.append((path, "Effacer", height))
    assert clears, "aucune recherche faite : « Effacer » n'est jamais vérifié"
    assert not found, found
