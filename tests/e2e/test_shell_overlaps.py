"""Rien ne recouvre le menu ni le logo (look « Noir Premium », D-209).

Bureau : la traînée lumineuse du bas du menu reste sous la dernière rubrique à toutes les
hauteurs d'écran, comme sur les maquettes s1-13 et s1-16, rubrique fermée ou ouverte (plus haute
de 2 px en bas) ; le menu défile s'il le faut ; d'une page à l'autre, aucune rubrique ne bouge.
Téléphone : ni le bouton du menu ni rien de la barre du haut (la loupe de la recherche, la cloche)
ne touche le logo, sa goutte comprise, et le logo reste au milieu de l'écran, comme sur s1-07 et
s1-08.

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
PHONES = [
    (320, 640),
    (360, 740),
    (375, 812),
    (390, 844),
    (414, 896),
    (440, 956),
    (768, 1024),
    (1023, 768),
]
# Écart minimal entre deux boîtes, en pixels CSS : elles ne se touchent pas.
CLEARANCE = 4
# Entre un logo large et la loupe de la Direction et du bureau (I-12) : 8 px au moins.
SEARCH_CLEARANCE = 8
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
  // La goutte cachée du plus petit téléphone (D-716) n'a pas de boîte : elle ne compte pas.
  const parts = [brand, ...brand.querySelectorAll('.brand-logo, .brand-mark, .brand-name')]
    .filter((element) => element.getClientRects().length)
    .filter((element) => !element.classList.contains('visually-hidden'))
    .map(box);
  const union = parts.reduce((a, b) => ({
    left: Math.min(a.left, b.left), top: Math.min(a.top, b.top),
    right: Math.max(a.right, b.right), bottom: Math.max(a.bottom, b.bottom),
  }));
  const selector = '.menu-button, .topbar > *';
  const buttons = [...document.querySelectorAll(selector)]
    .filter((element) => element.getClientRects().length)
    .map((element) => ({name: element.className, ...box(element)}));
  return {brand: union, buttons, width: innerWidth};
}"""

# Le menu d'une page à l'autre (P50-7) : ces pages, et le nombre de lignes de leur rubrique.
STEADY_SIZES = [(1280, 720), (1440, 900), (1920, 950)]
MENU_PAGES = {"/": 1, "/bons/": 2, "/chantiers/": 1, "/discussions/": 2, "/tableaux/": 1}
MENU_LINKS = """() => [...document.querySelectorAll('#site-nav .nav-link')].map((link) => {
  const words = document.createRange();
  words.selectNodeContents(link.querySelector('.nav-text') || link);
  const text = words.getBoundingClientRect();
  const frame = link.getBoundingClientRect();
  return {
    open: link.getAttribute('aria-current') === 'page',
    middle: text.top + text.height / 2,
    lines: Math.round(text.height / parseFloat(getComputedStyle(link).lineHeight)),
    above: text.top - frame.top,
    below: frame.bottom - text.bottom,
  };
})"""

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


def _apart(a: dict, b: dict, clearance: float = CLEARANCE) -> bool:
    """Vrai si les deux boîtes sont séparées d'au moins « clearance » sur un axe."""
    return (
        a["right"] + clearance <= b["left"]
        or b["right"] + clearance <= a["left"]
        or a["bottom"] + clearance <= b["top"]
        or b["bottom"] + clearance <= a["top"]
    )


@pytest.mark.parametrize(("username", "last"), LAST_LINKS)
def test_the_wave_of_the_menu_stays_under_its_last_link(page: Page, username: str, last: str):
    _login(page, username)
    header = page.locator(".site-header")
    links = page.locator("#site-nav .nav-link")
    wave = header.locator(".side-streak")
    page.goto(f"{BASE_URL}/")
    # La dernière rubrique fermée (tableau de bord), puis ouverte sur sa page : plus haute.
    pages = [("/", "fermée"), (links.last.get_attribute("href"), "ouverte")]
    for width, height in DESKTOPS:
        page.set_viewport_size({"width": width, "height": height})
        for path, state in pages:
            page.goto(f"{BASE_URL}{path}")
            expect(links.last).to_have_text(last)
            if state == "ouverte":
                expect(links.last).to_have_attribute("aria-current", "page")
            expect(wave).to_be_visible()
            for scrolled in (False, True):
                if scrolled:  # menu défilé jusqu'en bas : la traînée suit
                    header.evaluate(SCROLL_TO_END)
                link, streak, sidebar = (
                    links.last.bounding_box(),
                    wave.bounding_box(),
                    header.bounding_box(),
                )
                where = f"{width} × {height}, {last} {state}{' (menu défilé)' if scrolled else ''}"
                assert link["y"] + link["height"] + CLEARANCE <= streak["y"], f"{where} : recouvert"
                assert sidebar["x"] <= streak["x"], f"{where} : traînée hors du menu"
                assert streak["x"] + streak["width"] <= sidebar["x"] + sidebar["width"], where
            if (width, height) in MOCKUP_SIZES:
                header.evaluate(SCROLL_TO_TOP)
                streak = wave.bounding_box()
                where = f"{width} × {height}, {last} {state}"
                assert streak["y"] + streak["height"] <= height, f"{where} : traînée coupée"


NAME_LINES = """() => {
  const name = document.querySelector('.site-header .brand-name');
  const own = name.getBoundingClientRect(), block = name.parentElement.getBoundingClientRect();
  return {
    lines: own.height / parseFloat(getComputedStyle(name).lineHeight),
    whole: own.top >= block.top - 0.5 && own.bottom <= block.bottom + 0.5,
  };
}"""


def test_a_long_company_name_takes_three_whole_lines_in_the_menu(page: Page):
    """R57-6 (D-716) : sans logo, trois lignes du nom au plus au-dessus du menu, puis « … » ; la
    quatrième se voyait tranchée. À la hauteur des maquettes, et sur un écran bas."""
    _login(page, "direction.demo")
    for width, height in sorted(MOCKUP_SIZES):
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{BASE_URL}/")
        for text, most in (
            (LONG_NAME, 3),
            ("Entreprise Fictive de Sanitaire " * 3, 3),
            ("Exemple", 1),
        ):
            page.evaluate(BRAND, {"kind": "name", "text": text})
            found = page.evaluate(NAME_LINES)
            where = f"{width} × {height}, {text[:12]} : {found}"
            assert found["whole"] and round(found["lines"], 1) <= most, where


@pytest.mark.parametrize("touch", [False, True], ids=["souris", "doigt"])
def test_the_open_entry_never_moves_the_others(new_context, touch: bool):
    """P50-7 (D-729) : d'une page à l'autre, chaque rubrique du menu garde sa place, que l'ouverte
    tienne sur une ligne ou sur deux ; les deux lignes de l'ouverte ne touchent pas son cadre."""
    page = new_context(has_touch=touch, is_mobile=touch).new_page()
    _login(page, "direction.demo")
    for width, height in STEADY_SIZES:
        page.set_viewport_size({"width": width, "height": height})
        places = {}
        for path, lines in MENU_PAGES.items():
            page.goto(f"{BASE_URL}{path}")
            links = page.evaluate(MENU_LINKS)
            opened = [link for link in links if link["open"]]
            where = f"{width} × {height}, {path} : {opened}"
            assert [link["lines"] for link in opened] == [lines], where
            assert min(opened[0]["above"], opened[0]["below"]) >= 3, f"{where} : contre le cadre"
            places[path] = [link["middle"] for link in links]
        for path, middles in places.items():
            moved = [abs(a - b) for a, b in zip(places["/"], middles, strict=True)]
            assert max(moved) <= 0.5, f"{width} × {height}, {path} : le menu bouge de {max(moved)}"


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
                near = SEARCH_CLEARANCE if "search-link" in button["name"] else CLEARANCE
                assert _apart(brand, button, near), f"{where} : {button['name']} touche le logo"
