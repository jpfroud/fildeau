"""Cibles au doigt au téléphone : 44 px de haut au moins (D-357).

Relevé du vrai Safari d'iOS (iPhone 17 Pro Max, 21.12.2026) : numéros des listes à 32 px et
leurs flèches à 36 px, cases de l'équipe d'un chantier à 30 px, choix segmentés à 38 px, flèches
du mois des heures à 26 px, liens des jours du relevé d'heures à 18 px. Mesures à la taille du
téléphone de JP et à celle du plus petit ; aucune cible n'en recouvre une autre (la marge
intérieure d'un lien dans le texte ne déborde ni sur un champ ni sur un bouton voisin). Ne
comptent pas : ce que la page cache (filtres repliés derrière « Filtrer »), ni une barre qui
reste à l'écran (le bouton « Démarrer » de la fiche) devant ce qui défile dessous.

Ailleurs : les onglets (D-352), les recherches et leur « Effacer » (D-355,
``test_phone_fields.py``) ; les menus déroulants ne sont pas des liens. Les liens « ← Retour »
(20 px) deviennent le bouton carré de l'en-tête de page (lot L2) : ils ne sont pas mesurés ici.
"""

import os
import re
import secrets
import string

import pytest
from playwright.sync_api import Page

from tests.e2e.test_field import TECHNICIAN
from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, _login, _new_request, _plan, _today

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

# Pages où le relevé a trouvé des cibles trop petites. (page, motifs, fin) : de la page, le premier
# lien de chaque motif tour à tour, puis la fin d'adresse (les numéros dépendent des données).
PAGES = {
    "bureau.demo": [
        "/suivi/",
        "/a-facturer/",
        "/a-reprogrammer/",
        "/depot/",
        "/entretiens/",
        "/bons/deposer/",
        "/heures/",
        "/heures/demandes/",
        ("/heures/", (r"/heures/\d+/",), ""),
        # « Demandes » ne montre que ce qui n'est pas encore planifié (décision 27), parfois rien
        # dans les données fictives : la fiche et l'immeuble s'ouvrent depuis le « Suivi ».
        "/interventions/",
        ("/suivi/", (r"/interventions/\d{4}-\d{4}/",), ""),
        ("/suivi/", (r"/interventions/\d{4}-\d{4}/", r"/repertoire/immeubles/\d+/"), ""),
        "/chantiers/nouveau/",
        "/documents/ajouter/",
        "/",
    ],
    "technicien.demo": [
        "/profil/heures/",
        "/notifications/",
        "/mes-interventions/",
        "/mes-interventions/semaine/",
        "/",
    ],
}

# Cibles visibles du contenu : la plus basse ligne de chacune (un lien sur deux lignes compte
# ligne par ligne) et les cibles qui se recouvrent.
MEASURE = """() => {
  const skip = '.tabs a, .list-search-clear';
  const all = [...document.querySelectorAll(
    'main a[href], main button, main summary, main label:has(> input[type=checkbox]),'
    + ' main label:has(> input[type=radio])')];
  const back = (el) => el.matches('a') && el.textContent.trim().startsWith('←');
  const targets = all.filter((el) => {
    const box = el.getBoundingClientRect();
    return !el.matches(skip) && !back(el) && box.width > 1 && box.height > 1
      && el.checkVisibility({visibilityProperty: true});
  });
  // Barre collée à l'écran (sticky, fixed) : elle passe devant ce qui défile, par dessin.
  const floating = (el) => {
    for (let node = el; node && node !== document.body; node = node.parentElement) {
      if (['sticky', 'fixed'].includes(getComputedStyle(node).position)) return true;
    }
    return false;
  };
  const name = (el) => (el.textContent || el.getAttribute('aria-label') || el.className)
    .trim().replace(/\\s+/g, ' ').slice(0, 40);
  const small = [];
  for (const el of targets) {
    const height = Math.min(...[...el.getClientRects()].map((r) => r.height));
    if (height < 43.95) small.push([name(el), Math.round(height * 10) / 10]);
  }
  const overlaps = [];
  const boxes = targets.map((el) => [el, el.getBoundingClientRect()]);
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const [a, ra] = boxes[i];
      const [b, rb] = boxes[j];
      if (a.contains(b) || b.contains(a) || floating(a) !== floating(b)) continue;
      const wide = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left);
      const high = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
      if (wide > 1 && high > 1) overlaps.push([name(a), name(b), Math.round(high)]);
    }
  }
  return {count: targets.length, small, overlaps};
}"""


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


def _path(page: Page, entry) -> str:
    if isinstance(entry, str):
        return entry
    path, patterns, rest = entry
    for pattern in patterns:
        page.goto(f"{BASE_URL}{path}")
        links = page.eval_on_selector_all("main a[href]", "els => els.map((a) => a.pathname)")
        path = next((link for link in links if re.fullmatch(pattern, link)), None)
        assert path, pattern
    return f"{path}{rest}"


def _measured(page: Page, path: str):
    page.goto(f"{BASE_URL}{path}")
    found = page.evaluate(MEASURE)
    assert found["count"], path
    return [(path, *item) for item in found["small"]], [(path, *i) for i in found["overlaps"]]


@pytest.mark.parametrize("screen", PHONES)
@pytest.mark.parametrize("role", sorted(PAGES))
def test_targets_reach_44_px_and_never_overlap(page: Page, role: str, screen: str):
    """D-357 : chaque lien, bouton et case du contenu fait au moins 44 px de haut au téléphone,
    sans recouvrir une autre cible."""
    _login(page, role)
    small, overlaps = [], []
    for entry in PAGES[role]:
        found = _measured(page, _path(page, entry))
        small += found[0]
        overlaps += found[1]
    assert not small, small
    assert not overlaps, overlaps


def test_the_field_sheet_targets_reach_44_px(new_context):
    """D-357 : fiche d'une demande au téléphone du technicien (comme s1-08), numéro de l'en-tête
    compris, à la taille du téléphone de JP puis à celle du plus petit."""
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    office = new_context(viewport={"width": 1280, "height": 800}).new_page()
    _login(office, "bureau.demo")
    number = _new_request(office, token)
    _plan(office, number, slot="Matin", check=[TECHNICIAN], day=_today())
    phone = new_context(viewport={"width": 440, "height": 956}).new_page()
    _login(phone, "technicien.demo")
    small, overlaps = [], []
    for size in ({"width": 440, "height": 956}, {"width": 320, "height": 568}):
        phone.set_viewport_size(size)
        found = _measured(phone, f"/mes-interventions/{number}/")
        small += [(size["width"], *item) for item in found[0]]
        overlaps += [(size["width"], *item) for item in found[1]]
    assert not small, small
    assert not overlaps, overlaps
