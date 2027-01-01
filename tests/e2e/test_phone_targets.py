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
from playwright.sync_api import Page, expect

from tests.e2e.shell import type_duration
from tests.e2e.test_field import TECHNICIAN
from tests.e2e.test_planning import (
    BASE_URL,
    DEMO_PASSWORD,
    _label,
    _login,
    _new_request,
    _plan,
    _today,
)
from tests.e2e.test_stock import _article, _family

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

# Pages où le relevé a trouvé des cibles trop petites. (page, motifs, fin) : de la page, un lien de
# chaque motif tour à tour, puis la fin d'adresse (les numéros dépendent des données).
REQUEST = r"/interventions/\d{4}-\d{4}/"
BUILDING = r"/repertoire/immeubles/\d+/"
PAGES = {
    "bureau.demo": [
        "/suivi/",
        "/a-facturer/",
        "/a-reprogrammer/",
        "/depot/",
        # Dépôt et Géolocalisation (lot L7) : listes, familles, saisie d'un article, d'un véhicule.
        "/depot/mouvements/",
        "/depot/familles/",
        "/depot/articles/nouveau/",
        "/geolocalisation/",
        "/geolocalisation/vehicules/",
        "/geolocalisation/vehicules/nouveau/",
        "/entretiens/",
        "/bons/deposer/",
        "/heures/",
        "/heures/demandes/",
        ("/heures/", (r"/heures/\d+/",), ""),
        # « À planifier » ne montre que ce qui n'est pas encore planifié (décision 27), parfois rien
        # dans les données fictives : la fiche et ses liens s'ouvrent depuis le « Suivi ».
        "/interventions/",
        # « Qui est disponible » : un numéro par travail, un « + » par plage libre (P43-11).
        "/planning/jour/",
        ("/suivi/", (REQUEST,), ""),
        ("/suivi/", (REQUEST, r"/repertoire/demandeurs/\d+/"), ""),
        ("/suivi/", (REQUEST, BUILDING), ""),
        ("/suivi/", (REQUEST, BUILDING, r"/repertoire/lieux/\d+/"), ""),
        "/chantiers/nouveau/",
        "/documents/ajouter/",
        # Les liens d'une cellule de tableau (D-914).
        "/tableaux/chantiers/",
        "/tableaux/sans-bon/",
        "/",
    ],
    # La Direction seule règle la réception des positions et reprend les fichiers Excel (lot L7).
    "direction.demo": [
        "/geolocalisation/positions/",
        "/tableaux/import/",
    ],
    "technicien.demo": [
        "/depot/pris/",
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


def _follow(page: Page, path: str, patterns) -> str | None:
    """Au bout des motifs, le premier chemin qui va jusque-là : une maison, dont l'adresse seule
    suffit (D-737), n'a pas de lieu à ouvrir."""
    if not patterns:
        return path
    page.goto(f"{BASE_URL}{path}")
    links = page.eval_on_selector_all("main a[href]", "els => els.map((a) => a.pathname)")
    wanted = [link for link in dict.fromkeys(links) if re.fullmatch(patterns[0], link)]
    return next(filter(None, (_follow(page, link, patterns[1:]) for link in wanted)), None)


def _path(page: Page, entry) -> str:
    if isinstance(entry, str):
        return entry
    path, patterns, rest = entry
    found = _follow(page, path, patterns)
    assert found, f"{path} {patterns}"
    return f"{found}{rest}"


def _measured(page: Page, path: str):
    page.goto(f"{BASE_URL}{path}")
    found = page.evaluate(MEASURE)
    assert found["count"], path
    return [(path, *item) for item in found["small"]], [(path, *i) for i in found["overlaps"]]


@pytest.fixture(scope="module")
def _a_stock_movement(browser):
    """« Mouvements » n'a rien à toucher tant que le dépôt est vide, et seul un autre fichier
    d'essais le remplissait : un article et son stock de départ, ici, quel que soit l'ordre."""
    context = browser.new_context(viewport={"width": 1280, "height": 800}, locale="fr-CH")
    page = context.new_page()
    _login(page, "bureau.demo")
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    _family(page, f"Famille {token}")
    _article(page, f"Famille {token}", f"Raccord {token}", start="5", threshold="1")
    context.close()


@pytest.mark.usefixtures("_a_stock_movement")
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


# Ce que le doigt ouvre en touchant l'heure d'une intervention, sous son numéro.
TOUCHED = """(link) => {
  link.scrollIntoView({block: 'center'});
  const time = link.parentElement.querySelector('.ts-item-text').getBoundingClientRect();
  const found = document.elementFromPoint(time.left + 4, time.top + time.height / 2);
  return found.closest('a')?.getAttribute('href');
}"""

# La ligne d'un chantier, telle que le gabarit l'écrit : aucune donnée d'essai n'en met une ici.
SITE_LINE = """() => document.querySelector('.ts-items').insertAdjacentHTML('beforebegin',
  '<ul class="ts-items"><li class="ts-item-site"><a href="/chantiers/x/">Villa Fictive</a>'
  + ' · <span class="ts-item-text">8 h</span></li></ul>')"""

# À la tablette : l'heure à droite du numéro, le travail dessous, au bord du numéro, le tout dans la
# ligne de son jour.
PLACED = """(number) => {
  const box = (el) => el.getBoundingClientRect();
  const item = number.parentElement;
  const [link, time, work, day] = [
    number, item.querySelector('.ts-item-text'), item.querySelector('.ts-item-work'),
    number.closest('tr'),
  ].map(box);
  return {
    beside: time.left >= link.right && Math.abs(time.top - link.top) < 2,
    under: Math.abs(work.left - link.left) < 1 && work.top >= time.bottom - 1,
    inside: link.top >= day.top && work.bottom <= day.bottom,
  };
}"""


def test_the_interventions_of_a_day_never_share_a_target(new_context):
    """D-357, « Mes heures » : deux interventions du même jour ont chacune leur cible de 44 px ;
    toucher l'heure écrite sous un numéro ouvre cette intervention, jamais la voisine."""
    office = new_context(viewport={"width": 1280, "height": 800}).new_page()
    _login(office, "bureau.demo")
    numbers = []
    for _ in range(2):
        token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
        number = _new_request(office, token)
        _plan(office, number, slot="Matin", check=[TECHNICIAN], day=_today())
        office.goto(f"{BASE_URL}/interventions/{number}/heures/")
        office.get_by_label(TECHNICIAN, exact=True).check()
        office.get_by_label(_label("Jour")).fill(_today())
        type_duration(office, "Ou une durée", "", "30")
        office.get_by_role("button", name="Ajouter les heures").click()
        expect(office.get_by_text("Heures ajoutées.")).to_be_visible()
        numbers.append(number)
    for touch in (False, True):
        phone = new_context(viewport={"width": 390, "height": 844}, has_touch=touch).new_page()
        _login(phone, "technicien.demo")
        for width in (320, 390, 440):
            phone.set_viewport_size({"width": width, "height": 844})
            found = _measured(phone, "/profil/heures/")
            assert found == ([], []), (width, touch, found)
            for number in numbers:
                link = phone.locator("a.ts-item-number", has_text=number)
                assert link.evaluate(TOUCHED) == link.get_attribute("href"), (width, number)
            phone.evaluate(SITE_LINE)  # vu sur l'iPhone : un lien de 20 px de haut
            found = phone.evaluate(MEASURE)
            assert (found["small"], found["overlaps"]) == ([], []), (width, touch, found)
    # Constat 45 (D-615) : sur tablette, le travail a toute sa colonne au lieu d'un reste de 50 px.
    tablet = new_context(viewport={"width": 820, "height": 1180}, has_touch=True).new_page()
    _login(tablet, "technicien.demo")
    for width in (744, 820):
        tablet.set_viewport_size({"width": width, "height": 1180})
        assert _measured(tablet, "/profil/heures/") == ([], []), width
        for number in numbers:
            placed = tablet.locator("a.ts-item-number", has_text=number).evaluate(PLACED)
            assert all(placed.values()), (width, number, placed)
