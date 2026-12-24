"""Bureau : l'en-tête d'une page tient avec un nom très long (passe bureau et tablette, D-360).

Pire cas fixe saisi par l'interface : une adresse très longue (bouton de retour de la fiche d'un
lieu et de « Modifier l'immeuble », qui la lit aux lecteurs d'écran), une raison sociale et un
article du dépôt d'un seul mot, un logement au nom d'un seul mot. Du plus petit écran du bureau
(1024 × 768) à 1366 × 768, tablette en paysage comprise (1180 × 820) : la page ne défile pas de
côté, le titre ne passe ni sous la cloche ni sous le compte, ni sur le bouton de retour, et il
garde une largeur lisible (jamais une colonne de lettres). Les pages des véhicules ont le même
en-tête que les autres : bouton carré « ‹ » à gauche du titre, sur sa ligne (D-143, D-365).

Boîtes lues dans le navigateur, avec les polices de la CI (plus larges que celles du poste).
Même serveur et mêmes comptes fictifs que tests/e2e/test_access.py.
"""

import re
import secrets
import string
from datetime import date, timedelta

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import new_request
from tests.e2e.test_planning import BASE_URL, DEMO_PASSWORD, NUMBER, REQUIRED, _label, _login

pytestmark = pytest.mark.e2e

# Du plus petit écran du bureau au portable courant, tablette en paysage comprise.
SIZES = [(1024, 768), (1180, 820), (1366, 768)]
# Largeur minimale d'un titre lisible, en pixels CSS (avant la correction : 0 à 49 px).
READABLE = 160
ARTICLE = re.compile(r"/depot/articles/\d+/$")
# Pire cas fixe : un mot de 45 lettres, un logement d'un seul mot, une rue et une localité
# très longues.
WORD = "Sanitärinstallationsgenossenschaftsverwaltung"
UNIT = "Sanitärinstallationsgenossenschaft"
STREET = "Chemin des Grands-Champs-de-la-Vieille-Ferme-du-Haut-Plateau"
CITY = "Chêne-Bougeries-Conches-et-Vandœuvres"

HEADER = """() => {
  const box = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width};
  };
  const h1 = document.querySelector('main h1');
  const back = document.querySelector('main .page-head > a.back');
  const lines = [];
  const walker = document.createTreeWalker(h1, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    if (!walker.currentNode.textContent.trim()) continue;
    const range = document.createRange();
    range.selectNodeContents(walker.currentNode);
    for (const r of range.getClientRects()) {
      if (r.width > 1 && r.height > 1) {
        lines.push({left: r.left, top: r.top, right: r.right, bottom: r.bottom});
      }
    }
  }
  return {
    viewport: window.innerWidth,
    sideways: document.documentElement.scrollWidth - window.innerWidth,
    title: box(h1), back: box(back), backText: back ? back.textContent : null,
    topbar: box(document.querySelector('nav.topbar')), lines,
  };
}"""


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if REQUIRED:
        pytest.fail(message)
    pytest.skip(message)


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def _meet(a: dict | None, b: dict | None) -> bool:
    """Deux boîtes se recouvrent (un pixel de tolérance pour les arrondis)."""
    if not a or not b:
        return False
    return (
        a["left"] < b["right"] - 1
        and b["left"] < a["right"] - 1
        and a["top"] < b["bottom"] - 1
        and b["top"] < a["bottom"] - 1
    )


def _check_header(page: Page, where: str) -> None:
    m = page.evaluate(HEADER)
    note = f"{where} : {m}"
    assert m["sideways"] <= 0, f"la page défile de côté de {m['sideways']} px — {note}"
    assert m["title"]["width"] >= READABLE, f"titre trop étroit — {note}"
    for line in m["lines"]:
        assert not _meet(line, m["topbar"]), f"titre sous la cloche ou le compte — {note}"
        assert not _meet(line, m["back"]), f"titre sur le bouton de retour — {note}"
        assert line["right"] <= m["viewport"], f"titre hors de l'écran — {note}"


def _request(page: Page, token: str) -> str:
    """Une demande sur un lieu au pire cas : renvoie l'adresse de sa fiche."""
    new_request(page)
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"{WORD}{token}")
    page.locator("#id_requester_kind").select_option("regie")
    page.get_by_label(_label("Rue")).fill(f"{STREET}-{token}")
    page.get_by_label(_label("N°")).fill("147bis")
    page.get_by_label(_label("NPA")).fill("1224")
    page.get_by_label(_label("Localité")).fill(CITY)
    page.get_by_label(_label("Étage")).fill("12")
    page.get_by_label(re.compile("^N° ou nom du logement")).fill(UNIT)
    page.get_by_label(_label("Description de la demande")).fill(f"Robinet {token} qui fuit.")
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    return page.url


def _article(page: Page, token: str) -> str:
    """Un article du dépôt au nom d'un seul mot, dans une famille neuve : renvoie sa fiche."""
    page.goto(f"{BASE_URL}/depot/familles/")
    page.get_by_label(_label("Nom de la famille")).fill(f"Famille {token}")
    page.get_by_role("button", name="Ajouter la famille").click()
    expect(page.get_by_text(f"Famille « Famille {token} » ajoutée.")).to_be_visible()
    page.goto(f"{BASE_URL}/depot/")
    # Le bouton de la barre de la liste : la carte d'une liste vide le répète (B-F13).
    page.locator(".list-bar").get_by_role("link", name="Nouvel article").click()
    page.get_by_label(_label("Famille")).select_option(label=f"Famille {token}")
    page.get_by_label(_label("Nom")).fill(f"{WORD}{token}")
    page.get_by_label(_label("Unité")).select_option("pce")
    page.get_by_label(_label("Stock de départ")).fill("5")
    page.get_by_role("button", name="Enregistrer l'article").click()
    expect(page).to_have_url(ARTICLE)
    return page.url


def test_long_names_never_break_the_desktop_header(page: Page):
    """G1 et G2 du relevé : retour vers une adresse longue et titre d'un seul mot, du bureau à la
    tablette."""
    token = _token()
    _login(page, "direction.demo")
    request = _request(page, token)
    location = page.locator("main a[href*='/repertoire/lieux/']").first.get_attribute("href")
    requester = page.locator("main a[href*='/repertoire/demandeurs/']").first.get_attribute("href")
    page.goto(f"{BASE_URL}{location}")
    building = page.locator("main .page-head > a.back").get_attribute("href")
    article = _article(page, token)
    pages = {
        "fiche du lieu": f"{BASE_URL}{location}",
        "Modifier l'immeuble": f"{BASE_URL}{building}modifier/",
        "fiche du demandeur": f"{BASE_URL}{requester}",
        "Modifier l'article": f"{article}modifier/",
        "Entrée d'un article": f"{article}entree/",
        "Inventaire d'un article": f"{article}inventaire/",
        "fiche de la demande": request,
    }
    for width, height in SIZES:
        page.set_viewport_size({"width": width, "height": height})
        for name, url in pages.items():
            response = page.goto(url)
            assert response is not None and response.ok, f"{name} ne s'ouvre pas : {url}"
            _check_header(page, f"{name} à {width} × {height}")
    # Le bouton de retour garde le nom entier, lu par les lecteurs d'écran.
    page.goto(f"{BASE_URL}{location}")
    back = page.locator("main .page-head > a.back")
    expect(back).to_contain_text(f"{STREET}-{token}")
    expect(back).to_contain_text(CITY)


def _check_beside(page: Page, where: str) -> None:
    """Le bouton de retour est à gauche du titre, sur sa ligne, puis l'en-tête tient."""
    m = page.evaluate(HEADER)
    assert m["back"], f"{where} : pas de bouton de retour — {m}"
    assert m["back"]["right"] <= m["title"]["left"], f"{where} : bouton au-dessus du titre — {m}"
    height = m["title"]["bottom"] - m["title"]["top"]
    assert abs(m["back"]["top"] - m["title"]["top"]) < height, f"{where} : {m}"
    _check_header(page, f"{where} à 1280 × 800")


@pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800})
def test_vehicle_pages_have_the_common_header(page: Page):
    """F5 du relevé : le retour à gauche du titre, sur sa ligne, comme partout (D-143, D-365) :
    ajout, fiche d'un véhicule, positions des véhicules."""
    digits = str(100000 + secrets.randbelow(900000))
    # Véhicule ordinaire, avec sa prochaine expertise : le serveur des essais est partagé, et la
    # liste des véhicules au téléphone (320 px, test_fleet) déborde encore avec la pastille
    # « Aucune échéance saisie ». Le titre d'un seul mot très long est essayé avec l'article.
    name = f"Fourgon {digits}"
    _login(page, "direction.demo")
    page.goto(f"{BASE_URL}/geolocalisation/vehicules/nouveau/")
    expect(page.get_by_role("heading", name="Nouveau véhicule")).to_be_visible()
    _check_beside(page, "Nouveau véhicule")
    page.get_by_label(_label("Nom")).fill(name)
    page.get_by_label(_label("Plaque")).fill(f"GE {digits}")
    expertise = date.today() + timedelta(days=200)
    page.get_by_label(_label("Prochaine expertise (facultatif)")).fill(expertise.isoformat())
    page.get_by_role("button", name="Ajouter le véhicule").click()
    expect(page.get_by_text("Véhicule ajouté.")).to_be_visible()
    # Sans le message de l'enregistrement, qui passe avant le lien de retour.
    page.reload()
    expect(page.get_by_role("heading", name=name)).to_be_visible()
    _check_beside(page, "fiche du véhicule")
    page.goto(f"{BASE_URL}/geolocalisation/positions/")
    expect(page.get_by_role("heading", name="Positions des véhicules")).to_be_visible()
    _check_beside(page, "Positions des véhicules")
