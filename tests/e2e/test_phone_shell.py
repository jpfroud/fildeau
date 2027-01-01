"""En-tête, zone de l'heure et barres d'onglets au téléphone (passe d'affichage, D-351, D-352).

Défauts vus par JP sur son iPhone (440 × 956 px), le 21.12.2026 : la traînée lumineuse de
l'en-tête coupait le ☰, la loupe et la cloche, et le ☰ était plus bas qu'elles ; page défilée,
le titre passait sous l'heure et la batterie ; les barres d'onglets s'arrêtaient avant le bord
droit du contenu, et celle des réglages passait sur trois lignes. Mesures dans la page, à la
taille de son téléphone et à celle du plus petit, et au bureau pour ce qui n'y change pas.
"""

import os
import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import REAL_LETTERS
from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, NUMBER, _login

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
DESK = pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800})

# Boîtes du ☰, du logo, de la loupe et de la cloche ; haut de la traînée (::after de l'en-tête).
HEADER = """() => {
  const box = (selector) => {
    const el = document.querySelector(selector);
    if (!el || !el.getClientRects().length) return null;
    const r = el.getBoundingClientRect();
    return {top: r.top, bottom: r.bottom, mid: (r.top + r.bottom) / 2};
  };
  const header = document.querySelector('.site-header');
  const after = getComputedStyle(header, '::after');
  return {
    menu: box('.menu-button'), brand: box('.brand'), search: box('.search-link'),
    bell: box('.bell'),
    streak: header.getBoundingClientRect().bottom - parseFloat(after.bottom)
      - parseFloat(after.height),
  };
}"""

# Une barre d'onglets : rangées, écarts aux bords du contenu, hauteur des onglets, onglet ouvert
# en vue, défilement de côté de la barre et de la page.
TABS = """(selector) => {
  const nav = document.querySelector(selector);
  const links = [...nav.querySelectorAll('a')];
  const host = nav.parentElement, hs = getComputedStyle(host);
  const hr = host.getBoundingClientRect(), r = nav.getBoundingClientRect();
  const inner = {
    left: hr.left + parseFloat(hs.paddingLeft) + parseFloat(hs.borderLeftWidth),
    right: hr.right - parseFloat(hs.paddingRight) - parseFloat(hs.borderRightWidth),
  };
  const current = nav.querySelector('[aria-current="page"]').getBoundingClientRect();
  const doc = document.documentElement;
  return {
    rows: new Set(links.map((a) => Math.round(a.getBoundingClientRect().top))).size,
    left: r.left - inner.left,
    right: inner.right - r.right,
    lowest: Math.min(...links.map((a) => a.getBoundingClientRect().height)),
    shown: current.left >= r.left - 1 && current.right <= r.right + 1,
    scrolls: nav.scrollWidth > nav.clientWidth + 1,
    page: doc.scrollWidth - doc.clientWidth,
  };
}"""
# Pire titre : une demande urgente née d'un entretien, ses deux pastilles écrites comme le serveur.
BOTH_PILLS = """() => {
  const line = document.querySelector('main h1 .title-line');
  for (const pill of line.querySelectorAll('.badge, .job-kind')) pill.remove();
  line.insertAdjacentHTML('beforeend', ' <span class="badge urgent">Urgent</span> <span class="'
    + 'job-kind job-kind--maintenance"><span>Entretien</span></span>');
}"""
# Mots du titre de la page écrits sur deux lignes ; un numéro compte pour un mot.
CUT_WORDS = r"""() => {
  const cut = [], walker = document.createTreeWalker(
    document.querySelector('main h1'), NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (node.parentElement.closest('.visually-hidden')) continue;
    for (const found of node.data.matchAll(/(?:CH-)?\d{4}-\d{3,5}|[^\s\u00a0-]+/g)) {
      const range = document.createRange();
      range.setStart(node, found.index);
      range.setEnd(node, found.index + found[0].length);
      const lines = new Set([...range.getClientRects()].map((r) => Math.round(r.top)));
      if (lines.size > 1) cut.push(found[0]);
    }
  }
  return cut;
}"""
# Les onglets d'« Interventions » avec des nombres de deux chiffres, écrits comme le serveur.
COUNTS = """() => {
  const [, again, invoice] = document.querySelectorAll('nav.section-tabs a');
  for (const extra of again.querySelectorAll('span')) extra.remove();
  const badge = document.createElement('span');
  badge.className = 'nav-badge';
  badge.textContent = '12';
  again.append(badge);
  invoice.textContent = 'À facturer (12)';
}"""


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


@pytest.mark.parametrize("role", ["bureau.demo", "technicien.demo"])
@pytest.mark.parametrize("screen", PHONES)
def test_header_icons_on_one_line_above_the_streak(page: Page, screen: str, role: str):
    """D-351 : ☰, logo, loupe (bureau) et cloche centrés sur une même ligne, la traînée dessous."""
    _login(page, role)
    box = page.evaluate(HEADER)
    icons = [box[name] for name in ("menu", "search", "bell") if box[name]]
    assert box["menu"] and box["bell"], box
    assert (box["search"] is not None) == (role == "bureau.demo"), box
    for name in ("menu", "brand", "search"):
        if box[name]:
            assert abs(box[name]["mid"] - box["bell"]["mid"]) <= 2, (name, box)
    assert box["streak"] >= max(icon["bottom"] for icon in icons) - 0.5, box


@pytest.mark.parametrize("screen", PHONES)
def test_status_bar_area_covered_on_phone(page: Page, screen: str):
    """D-351 : bande fixe de la couleur du fond en haut de l'écran, que Safari d'iOS reprend pour
    la zone de l'heure : pleine largeur, au moins 6 px, couleur pleine, sans effet."""
    _login(page, "bureau.demo")
    expect(page.locator(".status-cover")).to_be_visible()
    page.evaluate("window.scrollTo(0, 600)")
    cover = page.evaluate(
        """() => {
          const el = document.querySelector('.status-cover');
          const s = getComputedStyle(el), r = el.getBoundingClientRect();
          return {position: s.position, top: r.top, left: r.left, width: r.width,
                  height: r.height, color: s.backgroundColor, image: s.backgroundImage,
                  blur: s.backdropFilter || s.webkitBackdropFilter || 'none',
                  page: getComputedStyle(document.body).backgroundColor,
                  screen: document.documentElement.clientWidth};
        }"""
    )
    assert cover["position"] == "fixed", cover
    assert cover["top"] == 0 and cover["left"] == 0, cover
    assert cover["width"] == cover["screen"] and cover["height"] >= 6, cover
    assert cover["color"] == cover["page"] and cover["color"].startswith("rgb("), cover
    assert cover["image"] == "none" and cover["blur"] == "none", cover


@DESK
def test_no_status_bar_cover_at_the_desk(page: Page):
    _login(page, "bureau.demo")
    expect(page.locator(".status-cover")).to_be_hidden()


@pytest.mark.parametrize(
    ("path", "selector"),
    [("/suivi/", "nav.section-tabs"), ("/planning/", ".planning-bar > nav.tabs")],
)
@pytest.mark.parametrize("screen", PHONES)
def test_tab_bar_spans_the_content_on_one_row(page: Page, screen: str, path: str, selector: str):
    """D-352 : une seule rangée de toute la largeur du contenu, onglets de 44 px, onglet ouvert
    en vue, sans défiler de côté."""
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}{path}")
    page.evaluate(REAL_LETTERS)
    tabs = page.evaluate(TABS, selector)
    assert tabs["rows"] == 1, tabs
    assert abs(tabs["left"]) <= 1 and abs(tabs["right"]) <= 1, tabs
    assert tabs["lowest"] >= 44, tabs
    assert tabs["shown"], tabs
    assert tabs["page"] <= 0, tabs
    if screen == "440":
        assert tabs["scrolls"] is False, tabs


@pytest.mark.parametrize("screen", PHONES)
def test_the_settings_pages_unfold_from_one_line_on_phone(page: Page, screen: str):
    """I-22, D-406 : une ligne au nom de la page ouverte déplie toutes les pages de « Paramètres »,
    sans script ; elles se lisent toutes dans l'écran, à 44 px, sans défiler de côté."""
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/reglages/cout-horaire/")
    page.evaluate(REAL_LETTERS)
    line = page.locator(".section-menu > summary")
    links = page.locator("nav.section-tabs a")
    expect(links.first).to_be_hidden()
    assert links.count() > 5
    expect(line).to_contain_text("Coût horaire")
    expect(line).to_contain_text(f"{links.count()} réglages")
    box = line.bounding_box()
    assert box and box["height"] >= 44, box
    line.click()
    expect(links.last).to_be_visible()
    tabs = page.evaluate(TABS, "nav.section-tabs")
    assert tabs["scrolls"] is False and tabs["shown"], tabs
    assert tabs["lowest"] >= 44 and tabs["page"] <= 0, tabs
    links.get_by_text("Notifications", exact=True).click()
    expect(page).to_have_url(f"{BASE_URL}/reglages/notifications/")
    expect(line).to_contain_text("Notifications")
    expect(links.first).to_be_hidden()


@pytest.mark.parametrize(("width", "rows"), [(768, 2), (1024, 2), (1280, 1)])
def test_the_settings_tabs_stay_open_on_wider_screens(page: Page, width: int, rows: int):
    """D-406 : sur tablette et au bureau, la même barre d'onglets, toujours ouverte : deux rangées
    au plus, une seule à 1280 px ; la page ne défile pas de côté."""
    page.set_viewport_size({"width": width, "height": 800})
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/reglages/cout-horaire/")
    page.evaluate("document.fonts.ready")
    page.evaluate(REAL_LETTERS)
    expect(page.locator("nav.section-tabs")).to_be_visible()
    expect(page.locator(".section-menu > summary")).to_be_hidden()
    tabs = page.evaluate(TABS, "nav.section-tabs")
    assert tabs["rows"] <= rows, tabs
    assert tabs["scrolls"] is False and tabs["page"] <= 0, tabs


@pytest.mark.parametrize("width", [600, 544, 440, 390, 375, 360, 320])
@pytest.mark.parametrize(("address", "count"), [("repertoire/", 4), ("tableaux/chantiers/", 5)])
def test_every_tab_of_a_section_shows_on_phone(page: Page, address: str, count: int, width: int):
    """R-10, D-406 : les quatre onglets de « Bons régie / Demandes » (deux avec un nombre à trois
    chiffres) et les cinq de « Tableaux » pour le bureau se voient tous, sur deux rangées au plus
    (trois pour « Tableaux » à 320 px) ; aucun texte ne sort de son onglet."""
    page.set_viewport_size({"width": width, "height": 844})
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/{address}")
    page.evaluate("document.fonts.ready")
    page.evaluate(REAL_LETTERS)
    expect(page.locator("nav.section-tabs a")).to_have_count(count)
    if count == 4:
        page.evaluate(
            "const [first, second] = document.querySelectorAll('nav.section-tabs a');"
            "first.textContent = 'Bons reçus (128)'; second.textContent = 'À planifier (128)';"
        )
    tabs = page.evaluate(TABS, "nav.section-tabs")
    rows = 3 if (count, width) == (5, 320) else 2
    assert tabs["rows"] <= rows and tabs["scrolls"] is False, tabs
    assert tabs["lowest"] >= 44 and tabs["page"] <= 0, tabs
    cut = page.evaluate(
        "[...document.querySelectorAll('nav.section-tabs a')]"
        ".filter((a) => a.scrollWidth > a.clientWidth + 1).map((a) => a.textContent)"
    )
    assert cut == []


@pytest.mark.parametrize("width", [440, 320])
def test_a_very_long_name_wraps_in_the_directory(page: Page, width: int):
    """D-533 : le Répertoire montre ses listes sans recherche ; un nom et un détail d'un seul mot de
    trente grandes lettres passent à la ligne, la page ne glisse pas sur le côté."""
    page.set_viewport_size({"width": width, "height": 844})
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/repertoire/")
    page.evaluate("document.fonts.ready")
    assert page.locator(".row-list .row-card-title").count() > 0
    page.evaluate(
        """() => document.querySelectorAll('.row-list .row-card-title, .row-list .row-name .hint')
        .forEach((part) => { part.textContent = 'W' + 'm'.repeat(29); })"""
    )
    page.evaluate(REAL_LETTERS)
    assert (
        page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        <= 0
    )


@pytest.mark.parametrize("width", [390, 360])
def test_intervention_tabs_fit_with_their_counts(page: Page, width: int):
    """I-17 : « Suivi », « À reprogrammer 12 » et « À facturer (12) » tiennent sans défiler, sur un
    téléphone de 390 px comme sur un petit de 360 px."""
    page.set_viewport_size({"width": width, "height": 844})
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/suivi/")
    page.evaluate(COUNTS)
    page.evaluate("document.fonts.ready")
    page.evaluate(REAL_LETTERS)
    tabs = page.evaluate(TABS, "nav.section-tabs")
    assert tabs["scrolls"] is False and tabs["rows"] == 1, tabs
    assert tabs["lowest"] >= 44 and tabs["page"] <= 0, tabs


@pytest.mark.parametrize("width", [440, 390, 320])
def test_a_title_never_cuts_a_word_or_a_number(page: Page, width: int):
    """R-3, D-408 : la fiche d'une demande urgente née d'un entretien garde les mots de son titre
    entiers, ses pastilles à côté ou dessous, jamais dessus ; « Modifier l'intervention … » garde
    aussi son numéro."""
    page.set_viewport_size({"width": width, "height": 844})
    _login(page, "bureau.demo")
    page.goto(f"{BASE_URL}/suivi/")
    # Un titre de vrais mots : d'autres essais, joués avant sur la même base, créent des
    # interventions au mot unique de 30 lettres, plus large que l'écran.
    titles = page.locator("table.row-table .iv-title")
    titles.filter(has_not_text=re.compile(r"\S{25}")).first.click()
    expect(page).to_have_url(NUMBER)
    page.evaluate(BOTH_PILLS)
    page.evaluate("document.fonts.ready")
    page.evaluate(REAL_LETTERS)
    assert page.evaluate(CUT_WORDS) == []
    words = page.locator("main h1 .title-line > span").first.bounding_box()
    pill = page.locator("main h1 .badge.urgent").bounding_box()
    assert words and pill, (words, pill)
    beside = pill["x"] >= words["x"] + words["width"]
    assert beside or pill["y"] >= words["y"] + words["height"] - 1, (words, pill)
    assert page.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 0
    page.goto(f"{page.url}modifier/")
    page.evaluate("document.fonts.ready")
    page.evaluate(REAL_LETTERS)
    expect(page.locator("main h1 .nobr")).to_be_visible()
    assert page.evaluate(CUT_WORDS) == []
