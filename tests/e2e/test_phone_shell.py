"""En-tête, zone de l'heure et barres d'onglets au téléphone (passe d'affichage, D-351, D-352).

Défauts vus par JP sur son iPhone (440 × 956 px), le 21.12.2026 : la traînée lumineuse de
l'en-tête coupait le ☰, la loupe et la cloche, et le ☰ était plus bas qu'elles ; page défilée,
le titre passait sous l'heure et la batterie ; les barres d'onglets s'arrêtaient avant le bord
droit du contenu, et celle des réglages passait sur trois lignes. Mesures dans la page, à la
taille de son téléphone et à celle du plus petit, et au bureau pour ce qui n'y change pas.
"""

import os

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import REAL_LETTERS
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
    ("role", "path", "selector", "scrolls"),
    [
        # Huit onglets des réglages : une rangée qui défile, « Coût horaire » (le dernier) en vue.
        ("direction.demo", "/reglages/cout-horaire/", "nav.section-tabs", True),
        ("bureau.demo", "/suivi/", "nav.section-tabs", False),
        ("bureau.demo", "/planning/", ".planning-bar > nav.tabs", None),
    ],
)
@pytest.mark.parametrize("screen", PHONES)
def test_tab_bar_spans_the_content_on_one_row(
    page: Page, screen: str, role: str, path: str, selector: str, scrolls
):
    """D-352 : une seule rangée de toute la largeur du contenu, onglets de 44 px, onglet ouvert
    en vue ; trop d'onglets : la barre défile de côté, jamais la page."""
    _login(page, role)
    page.goto(f"{BASE_URL}{path}")
    tabs = page.evaluate(TABS, selector)
    assert tabs["rows"] == 1, tabs
    assert abs(tabs["left"]) <= 1 and abs(tabs["right"]) <= 1, tabs
    assert tabs["lowest"] >= 44, tabs
    assert tabs["shown"], tabs
    assert tabs["page"] <= 0, tabs
    if scrolls is not None and screen == "440":
        assert tabs["scrolls"] is scrolls, tabs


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
