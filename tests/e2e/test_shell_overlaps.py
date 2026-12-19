"""Rien ne recouvre le menu ni le logo (look « Noir Premium », D-209).

Bureau : la traînée lumineuse du bas du menu reste sous la dernière rubrique à toutes les
hauteurs d'écran, comme sur les maquettes s1-13 et s1-16 ; le menu défile s'il le faut.
Téléphone : la loupe de la recherche et la cloche ne touchent jamais le logo, sa goutte comprise,
et le logo reste au milieu de l'écran, comme sur s1-07 et s1-08.

Boîtes englobantes lues dans le navigateur, avec les polices de la CI (plus larges que celles
du poste). Même serveur et mêmes comptes fictifs que tests/e2e/test_access.py.
"""

import os

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, _login

pytestmark = pytest.mark.e2e

# Tailles de recette : maquettes s1-13 (1280 × 720) et s1-16 (1024 × 576), écrans courants,
# écrans très bas où le menu défile.
DESKTOPS = [
    (1280, 720),
    (1024, 576),
    (1024, 600),
    (1024, 704),
    (1280, 800),
    (1366, 768),
    (1440, 900),
    (1920, 1080),
    (1024, 480),
]
# À la hauteur des maquettes, la traînée se voit en entier sans faire défiler le menu.
MOCKUP_SIZES = {(1280, 720), (1024, 576)}
# Téléphones (s1-07, s1-08 : 390 × 844), du plus étroit à la tablette.
PHONES = [(320, 640), (360, 740), (375, 812), (390, 844), (414, 896), (768, 1024), (1023, 768)]
# Écart minimal entre deux boîtes, en pixels CSS : elles ne se touchent pas.
CLEARANCE = 4
# Écart toléré entre le milieu du logo et celui de l'écran, en pixels CSS.
CENTERED = 1.5
# Dernière rubrique du menu de chaque compte du bureau.
LAST_LINKS = [("direction.demo", "Paramètres"), ("bureau.demo", "Tableaux")]

# Logo des « Réglages » (base.html, branche logo_on_disk) : même balisage, image inventée de
# chaque forme (celui du kit fait 2,5 fois sa hauteur ; très large ; carré).
LOGOS = {"logo": (1100, 445), "logo-tres-large": (1600, 320), "logo-carre": (600, 600)}
# Pire cas fixe d'un nom d'entreprise sans espace (mémoire du projet : « W » puis 29 « m »).
LONG_NAME = "W" + "m" * 29

BRAND = """(variant) => {
  const brand = document.querySelector('.site-header .brand');
  if (variant.kind === 'name') {
    brand.innerHTML = '<span class="brand-mark" aria-hidden="true"></span>'
      + '<span class="brand-name"></span>';
    brand.querySelector('.brand-name').textContent = variant.text;
  } else if (variant.kind === 'logo') {
    const svg = `<svg xmlns='http://www.w3.org/2000/svg' width='${variant.width}' `
      + `height='${variant.height}'><rect width='100%' height='100%' fill='white'/></svg>`;
    brand.innerHTML = '<img class="brand-logo" alt="">'
      + '<span class="brand-name visually-hidden">Exemple</span>';
    brand.querySelector('img').src = 'data:image/svg+xml,' + encodeURIComponent(svg);
  }
}"""

LOADED = """() => [...document.querySelectorAll('.site-header .brand-logo')]
  .every((image) => image.complete)"""

BOXES = """() => {
  const box = (element) => {
    const r = element.getBoundingClientRect();
    return {left: r.left, top: r.top, right: r.right, bottom: r.bottom};
  };
  const brand = document.querySelector('.site-header .brand');
  const parts = [brand, ...brand.querySelectorAll('.brand-logo, .brand-mark, .brand-name')]
    .filter((element) => !element.classList.contains('visually-hidden'))
    .map(box);
  const union = parts.reduce((a, b) => ({
    left: Math.min(a.left, b.left), top: Math.min(a.top, b.top),
    right: Math.max(a.right, b.right), bottom: Math.max(a.bottom, b.bottom),
  }));
  const selector = '.menu-button, .topbar .search-link, .topbar .bell';
  const buttons = [...document.querySelectorAll(selector)]
    .filter((element) => element.getClientRects().length)
    .map((element) => ({name: element.className, ...box(element)}));
  return {brand: union, buttons, width: innerWidth};
}"""

SCROLL_TO_END = "(header) => header.scrollTo(0, header.scrollHeight)"
SCROLL_TO_TOP = "(header) => header.scrollTo(0, 0)"


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if os.environ.get("E2E_REQUIRED") == "1":
        pytest.fail(message)
    pytest.skip(message)


def _apart(a: dict, b: dict) -> bool:
    """Vrai si les deux boîtes sont séparées d'au moins CLEARANCE sur un axe."""
    return (
        a["right"] + CLEARANCE <= b["left"]
        or b["right"] + CLEARANCE <= a["left"]
        or a["bottom"] + CLEARANCE <= b["top"]
        or b["bottom"] + CLEARANCE <= a["top"]
    )


@pytest.mark.parametrize(("username", "last"), LAST_LINKS)
def test_the_wave_of_the_menu_stays_under_its_last_link(page: Page, username: str, last: str):
    _login(page, username)
    for width, height in DESKTOPS:
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{BASE_URL}/")
        header = page.locator(".site-header")
        links = page.locator("#site-nav .nav-link")
        expect(links.last).to_have_text(last)
        wave = header.locator(".side-streak")
        expect(wave).to_be_visible()
        for scrolled in (False, True):
            if scrolled:  # menu défilé jusqu'en bas : la traînée suit
                header.evaluate(SCROLL_TO_END)
            link, streak, sidebar = (
                links.last.bounding_box(),
                wave.bounding_box(),
                header.bounding_box(),
            )
            where = f"{width} × {height}{' (menu défilé)' if scrolled else ''}"
            assert link["y"] + link["height"] + CLEARANCE <= streak["y"], (
                f"{where} : {last} recouvert"
            )
            assert sidebar["x"] <= streak["x"], f"{where} : traînée hors du menu"
            assert streak["x"] + streak["width"] <= sidebar["x"] + sidebar["width"], where
        if (width, height) in MOCKUP_SIZES:
            header.evaluate(SCROLL_TO_TOP)
            streak = wave.bounding_box()
            assert streak["y"] + streak["height"] <= height, f"{width} × {height} : traînée coupée"


@pytest.mark.parametrize("username", ["bureau.demo", "technicien.demo"])
def test_header_buttons_never_touch_the_logo(page: Page, username: str):
    _login(page, username)
    variants = [("tel-quel", {"kind": "served"}), ("nom-long", {"kind": "name", "text": LONG_NAME})]
    variants += [
        (name, {"kind": "logo", "width": w, "height": h}) for name, (w, h) in LOGOS.items()
    ]
    for width, height in PHONES:
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{BASE_URL}/")
        expect(page.locator(".topbar .bell")).to_be_visible()
        if username == "bureau.demo":
            expect(page.locator(".topbar .search-link")).to_be_visible()
        for name, variant in variants:
            page.evaluate(BRAND, variant)
            page.wait_for_function(LOADED)
            found = page.evaluate(BOXES)
            brand, screen = found["brand"], found["width"]
            where = f"{width} × {height}, {name}"
            assert brand["left"] >= 0, f"{where} : logo hors de l'écran"
            assert brand["right"] <= screen, f"{where} : logo hors de l'écran"
            middle = (brand["left"] + brand["right"]) / 2
            assert abs(middle - screen / 2) <= CENTERED, f"{where} : logo pas au milieu ({middle})"
            for button in found["buttons"]:
                assert _apart(brand, button), f"{where} : {button['name']} touche le logo"
