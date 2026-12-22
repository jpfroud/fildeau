"""Champs de date, d'heure et menus déroulants sans apparence native (D-370, D-371).

Sur iPhone, le moteur de Safari garde aux champs de date et d'heure leur apparence native : il
leur impose alors ``box-sizing: content-box`` et une largeur minimale (``RenderThemeIOS``), si
bien que notre largeur de 100 % déborde de la marge intérieure et de la bordure (29 px, captures
de JP du 21.12.2026) ; un menu déroulant natif y perd aussi sa hauteur (42 px au lieu de 48).
Le WebKit de Playwright n'a pas ces règles d'iOS : l'essai contrôle donc la cause, dans les
styles calculés, sur l'inventaire des pages de chaque rôle (rubriques du menu, puis les pages
qu'elles ouvrent sur deux niveaux, une par forme d'adresse) : aucune apparence native, toujours
``border-box``, au moins 44 px de haut pour un champ affiché. Le rendu lui-même se vérifie
dans un Safari d'iPhone simulé (passe mobile).

Jamais ouvertes : les pages qui changent un état à l'ouverture (notification ouverte,
discussion lue, envoi d'essai) et les téléchargements. Même serveur et mêmes comptes fictifs
que tests/e2e/test_access.py.
"""

import re
from collections import deque
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Error, Page

from tests.e2e.shell import menu
from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, REQUIRED, _login

pytestmark = pytest.mark.e2e

KINDS = ("date", "time", "month", "week", "datetime-local")
CONTROLS = ", ".join([*(f'input[type="{kind}"]' for kind in KINDS), "select"])
SKIP = re.compile(
    r"^/(?:notifications/(?:\d|tout-lu|pastille)|discussions/(?:\d|fichiers)|urgences/\d"
    r"|pieces-jointes/|media/|static/|connexion|deconnexion|sw\.js)"
    r"|/(?:essai|rejoindre|absent|retirer|reactiver|archiver|valider|remettre|repondre|prendre"
    r"|renvoyer|envoyer|supprimer|annuler|export)/"
    r"|\.(?:pdf|xlsx|csv|zip|ics|png|jpe?g|webp|svg)$"
)
PAGES_PER_ROLE = 150
DEPTH = 3  # rubrique du menu, page qu'elle ouvre (fiche, liste), formulaire de cette page
TOUCH_PX = 44
# Ce que l'inventaire de chaque rôle doit au moins rencontrer : sans quoi l'essai ne prouverait
# rien (lien du menu renommé, page de saisie déplacée).
EXPECTED = {
    "direction.demo": {"date", "time", "select"},
    "bureau.demo": {"date", "time", "select"},
    "technicien.demo": {"date", "select"},
}
STYLES = """els => els.map(el => {
  const style = getComputedStyle(el);
  const box = el.getBoundingClientRect();
  return {
    kind: el.tagName === "SELECT" ? "select" : el.type,
    name: el.name || el.id || "",
    appearance: style.appearance || style.webkitAppearance,
    sizing: style.boxSizing,
    shown: box.width > 0 && box.height > 0,
    height: box.height,
  };
})"""


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if REQUIRED:
        pytest.fail(message)
    pytest.skip(message)


def _shape(path: str) -> str:
    """Une page par forme d'adresse : /interventions/2026-0001/ comme /interventions/2026-0002/."""
    return re.sub(r"\d+", "#", path)


def _paths(scope) -> list[str]:
    host = urlsplit(BASE_URL).netloc
    found = []
    for href in scope.locator("a[href]").evaluate_all("els => els.map(el => el.href)"):
        parts = urlsplit(href)
        if parts.netloc == host and parts.path.startswith("/") and not SKIP.search(parts.path):
            found.append(parts.path)
    return found


def _check(page: Page, path: str, problems: list[str], kinds: set[str]) -> None:
    for control in page.locator(CONTROLS).evaluate_all(STYLES):
        kinds.add(control["kind"])
        where = f"{path} {control['kind']} « {control['name']} »"
        if control["appearance"] != "none":
            problems.append(f"{where} : apparence {control['appearance']}")
        if control["sizing"] != "border-box":
            problems.append(f"{where} : {control['sizing']}")
        if control["shown"] and control["height"] < TOUCH_PX:
            problems.append(f"{where} : {control['height']:.0f} px de haut")


def _walk(page: Page, username: str) -> tuple[int, list[str], set[str]]:
    """Rubriques du menu (profondeur 1), puis les liens du contenu, jusqu'à ``DEPTH``."""
    _login(page, username)
    queue = deque((path, 1) for path in ["/", *_paths(menu(page))])
    shapes: set[str] = set()
    visited, problems, kinds = 0, [], set()
    while queue and visited < PAGES_PER_ROLE:
        path, depth = queue.popleft()
        if _shape(path) in shapes:
            continue
        shapes.add(_shape(path))
        try:
            response = page.goto(f"{BASE_URL}{path}")
        except Error as error:
            # Téléchargement sans extension reconnue : ce n'est pas une page.
            if "Download is starting" not in error.message:
                raise
            continue
        if (
            response is None
            or response.status >= 400
            or "text/html" not in (response.headers.get("content-type", ""))
        ):
            continue
        visited += 1
        _check(page, path, problems, kinds)
        if depth < DEPTH:
            queue.extend((link, depth + 1) for link in _paths(page.locator("main")))
    return visited, problems, kinds


@pytest.mark.browser_context_args(viewport={"width": 390, "height": 844})
@pytest.mark.parametrize("username", list(EXPECTED))
def test_no_date_time_or_select_control_keeps_its_native_look(page: Page, username: str):
    visited, problems, kinds = _walk(page, username)
    assert visited >= 5, f"{visited} page(s) seulement dans l'inventaire de {username}"
    assert EXPECTED[username] <= kinds, f"{username} : seulement {sorted(kinds)}"
    assert not problems, "\n".join(problems)
