"""Intervention saisie et planifiée en un seul envoi, dans un vrai navigateur (spéc. 023, T028).

Même serveur et mêmes comptes fictifs que tests/e2e/test_requests.py. Chaque passage invente
ses propres noms et adresses : les deux formats d'écran partagent la même base.
"""

import os
import re
import secrets
import string
from datetime import date, timedelta

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.shell import REAL_LETTERS, duration_boxes, new_request, type_duration

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
# « ?fait=1 » : après un travail déjà fait, la fiche propose d'ajouter les heures (V3).
NUMBER = re.compile(r"/interventions/(\d{4}-\d{4,})/(?:\?fait=1)?$")
WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
# Nombre de lignes qu'occupe le texte d'un élément.
ONE_LINE = """el => {
  const range = document.createRange();
  range.selectNodeContents(el);
  return new Set([...range.getClientRects()].map((box) => Math.round(box.top))).size;
}"""

VIEWPORTS = [
    pytest.param(
        "telephone",
        marks=pytest.mark.browser_context_args(viewport={"width": 390, "height": 844}),
    ),
    pytest.param(
        "bureau",
        marks=pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800}),
    ),
]

pytestmark = pytest.mark.e2e


@pytest.fixture(autouse=True)
def _server_configured():
    if BASE_URL and DEMO_PASSWORD:
        return
    message = "E2E_BASE_URL et FILDEAU_DEMO_PASSWORD sont nécessaires aux tests E2E."
    if REQUIRED:
        pytest.fail(message)
    pytest.skip(message)


def _label(text: str) -> re.Pattern:
    return re.compile(rf"^{re.escape(text)}\s*:?$")


def _login(page: Page, username: str) -> None:
    page.goto(f"{BASE_URL}/connexion/")
    page.get_by_label(_label("Identifiant")).fill(username)
    page.get_by_label(_label("Mot de passe")).fill(DEMO_PASSWORD)
    page.get_by_role("button", name="Se connecter").click()
    home = page.get_by_role("heading", name=re.compile("^(Bonjour|Tableau de bord)"))
    expect(home).to_be_visible()


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def _request(page: Page, token: str, description: str) -> None:
    """Demande d'un propriétaire inventé, tout inconnu du répertoire."""
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"Propriétaire Essai {token}")
    page.locator("#id_requester_kind").select_option("proprietaire")
    page.get_by_label(_label("Rue")).fill(f"Chemin {token}")
    page.get_by_label(_label("N°")).fill("3")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Étage")).fill("1er")
    page.get_by_label(re.compile("^N° ou nom du logement")).fill("App. 4")
    page.get_by_label(_label("Description de la demande")).fill(description)


def _long_day(day: date) -> str:
    return f"{WEEKDAYS[day.weekday()]} {day:%d.%m.%Y}"


def _no_side_scroll(page: Page) -> None:
    wide = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert wide <= 0, f"la page dépasse de {wide} px"


def _appointment_open(page: Page) -> None:
    """La partie « Rendez-vous » est toujours ouverte (FR-001, D-467) : rien à déplier."""
    expect(page.get_by_label(_label("Premier jour"))).to_be_visible()
    expect(page.locator("details.appointment")).to_have_count(0)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_entered_and_planned_in_one_send(page: Page, screen: str):
    _login(page, "bureau.demo")
    new_request(page)
    token = _token()
    description = f"Fuite d'essai {token}, saisie et planifiée en une fois."
    _request(page, token, description)
    _appointment_open(page)
    _no_side_scroll(page)

    # La journée de chacun suit le premier jour choisi (D-460), sans recharger la page. Sur un
    # réseau lent, une case cochée pendant que la liste revient reste cochée (T020).
    day = date.today() + timedelta(days=7)
    hint = page.locator("#workers-day-hint")
    expect(hint).to_have_text("Choisissez le premier jour pour voir la journée de chacun.")
    network = page.context.new_cdp_session(page)
    network.send("Network.enable")
    slow = {"offline": False, "downloadThroughput": -1, "uploadThroughput": -1}
    network.send("Network.emulateNetworkConditions", {**slow, "latency": 1500})
    page.get_by_label(_label("Premier jour")).fill(day.isoformat())
    first = page.locator("#workers-day input[name='workers']").first
    first.check()
    expect(hint).to_have_text(f"Sous chaque nom, sa journée du {_long_day(day)}.")
    network.send("Network.emulateNetworkConditions", {**slow, "latency": 0})
    expect(first).to_be_checked()
    # Défaut I-2 : « Début » et « Fin » côte à côte, leurs champs sur la même ligne.
    page.get_by_label("Heures précises", exact=True).check()
    start = page.locator("#id_start_time").bounding_box()
    end = page.locator("#id_end_time").bounding_box()
    assert end["x"] > start["x"] and abs(end["y"] - start["y"]) < 1
    page.get_by_label("Matin", exact=True).check()
    _no_side_scroll(page)

    # Double clic sur « Enregistrer » : un seul envoi enregistré (D-463).
    page.get_by_role("button", name="Enregistrer l'intervention").dblclick()
    expect(page).to_have_url(NUMBER)
    number = NUMBER.search(page.url).group(1)
    expect(page.get_by_text(f"Intervention {number} enregistrée et planifiée")).to_be_visible()
    # Une seule intervention à cette adresse inventée, quoi qu'ait fait le second clic ; planifiée,
    # elle est dans « Suivi » (« À planifier » ne montre que ce qui ne l'est pas, décision 27).
    page.goto(f"{BASE_URL}/suivi/?q={token}&etat=toutes")
    expect(page.locator("main table.row-table tbody tr")).to_have_count(1)

    # Défaut I-1 : au téléphone, le journal met chaque changement en bloc (date, heure et
    # personne, puis l'action, puis avant → après), sans couper la date.
    page.goto(f"{BASE_URL}/interventions/{number}/journal/")
    row = (
        page.locator("table.journal tbody tr")
        .filter(has=page.locator("td:nth-child(6):not(:empty)"))
        .first
    )
    when, action, after = (row.locator("td").nth(index) for index in (0, 2, 5))
    if screen == "telephone":
        assert when.evaluate(ONE_LINE) == 1
        assert when.bounding_box()["y"] < action.bounding_box()["y"] < after.bounding_box()["y"]
        # Une valeur effacée se lit « avant → (vide) », pas comme la valeur du moment : on
        # retire l'intervenant dans « Planifier ».
        page.goto(f"{BASE_URL}/interventions/{number}/planifier/")
        page.locator("#workers-day input[name='workers']:checked").uncheck()
        page.get_by_role("button", name="Enregistrer le rendez-vous").click()
        expect(page).to_have_url(NUMBER)
        page.goto(f"{BASE_URL}/interventions/{number}/journal/")
        erased = page.locator("table.journal tbody td:nth-child(5):not(:empty) + td:empty").first
        assert "(vide)" in erased.evaluate("cell => getComputedStyle(cell, '::before').content")
        # Sur tablette aussi, un changement par bloc : plus de colonne étroite qui coupait
        # « Intervenan / t » (R-114).
        page.set_viewport_size({"width": 1023, "height": 768})
        assert when.bounding_box()["y"] < action.bounding_box()["y"] < after.bounding_box()["y"]
    _no_side_scroll(page)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_work_already_done_goes_to_invoicing(page: Page, screen: str):
    _login(page, "bureau.demo")
    new_request(page)
    token = _token()
    _request(page, token, f"Joint d'essai {token}, changé hier.")
    _appointment_open(page)
    today = date.today()
    page.get_by_label(_label("Premier jour")).fill(today.isoformat())
    expect(page.locator("#workers-day-hint")).to_contain_text(_long_day(today))
    page.locator("#workers-day input[name='workers']").first.check()
    page.get_by_label("Toute la journée", exact=True).check()
    type_duration(page, "Durée comptée", "1", "30")
    page.get_by_label("Travail déjà fait").check()
    _no_side_scroll(page)
    page.get_by_role("button", name="Enregistrer l'intervention").click()
    expect(page).to_have_url(NUMBER)
    number = NUMBER.search(page.url).group(1)
    expect(
        page.get_by_text(
            f"Intervention {number} enregistrée et terminée : elle est dans « À facturer »."
        )
    ).to_be_visible()
    assert page.url.endswith("?fait=1")
    page.get_by_role("link", name="Ajouter ses heures").click()
    # Le formulaire en tête, déjà rempli (recette R18-2).
    expect(page).to_have_url(re.compile(rf"/interventions/{number}/heures/\?fait=1$"))


# Page plus courte (relecture de la PR 77, SC-008, FR-020 à FR-022, D-468) ----------------------

SHORT = [
    pytest.param(
        "telephone",
        4000,
        marks=pytest.mark.browser_context_args(viewport={"width": 390, "height": 844}),
    ),
    pytest.param(
        "bureau",
        2000,
        marks=pytest.mark.browser_context_args(viewport={"width": 1280, "height": 800}),
    ),
]
# La mesure se fait à dix intervenants (SC-008) : les cases suivantes, ajoutées par d'autres
# parcours de la même base, sont retirées le temps de la mesure (« hidden » ne les cacherait
# pas : la liste affiche ses cases en flex).
TEN_WORKERS = """() => [...document.querySelectorAll("#workers-day .pick-list > label")]
  .slice(10).forEach((label) => { label.remove(); })"""
# Le champ qui a le focus est entier, au-dessus du bouton collé en bas de la fenêtre.
CLEAR_OF_BUTTON = """() => {
  const field = document.activeElement.getBoundingClientRect();
  const bar = document.querySelector(".request-actions").getBoundingClientRect();
  return field.top >= 0 && field.bottom <= bar.top;
}"""


# Le type du demandeur et son e-mail, dessous ; le nom du contact et son téléphone, à côté.
BELOW, BESIDE = ("kind", "email"), ("name", "phone")


def _same_line(page: Page, first: str, second: str) -> None:
    left, right = (page.get_by_label(_label(name)).bounding_box() for name in (first, second))
    assert abs(left["y"] - right["y"]) < 1 and right["x"] > left["x"], f"{first} et {second}"


@pytest.mark.parametrize(("screen", "most"), SHORT)
def test_the_page_is_short_and_the_button_stays_in_sight(page: Page, screen: str, most: int):
    _login(page, "bureau.demo")
    today = date.today()
    page.goto(f"{BASE_URL}/interventions/nouvelle/?jour={today.isoformat()}")
    expect(page.locator("#workers-day-hint")).to_contain_text(_long_day(today))
    _no_side_scroll(page)
    save = page.get_by_role("button", name="Enregistrer l'intervention")
    expect(save).to_be_in_viewport()
    # « Facturer à quelqu'un d'autre » repliée partout ; « Pièces jointes » au téléphone.
    expect(page.locator("details.invoice")).not_to_have_attribute("open", "")
    attachments = page.locator("details.attachments")
    if screen == "telephone":
        expect(attachments).not_to_have_attribute("open", "")
        for first, second in (("Rue", "N°"), ("NPA", "Localité"), ("Premier jour", "Dernier jour")):
            _same_line(page, first, second)
    else:
        expect(attachments).to_have_attribute("open", "")
        # Deux colonnes : la demande et son rendez-vous à droite du demandeur.
        requester = page.locator("fieldset.section").first.bounding_box()
        demand = page.locator("fieldset.demand").bounding_box()
        appointment = page.locator("fieldset.appointment").bounding_box()
        assert demand["x"] >= requester["x"] + requester["width"]
        assert appointment["x"] == demand["x"] and appointment["y"] > demand["y"]
    # Chaque champ de l'adresse garde sa place sous « Lieu », même quand « Son adresse » est vide.
    for name in ("Rue", "N°", "NPA", "Localité"):
        assert page.get_by_label(_label(name)).bounding_box()["width"] >= 80, name
    page.evaluate(TEN_WORKERS)
    height = page.evaluate("document.documentElement.scrollHeight")
    assert height <= most, f"la page fait {height} px"
    # Au clavier, le champ suivant la liste ne passe pas sous le bouton (FR-022).
    page.locator("#workers-day input[name='workers']").last.focus()
    page.keyboard.press("Tab")
    expect(duration_boxes(page, "Durée comptée")[0]).to_be_focused()
    page.wait_for_function(CLEAR_OF_BUTTON)
    expect(save).to_be_in_viewport()

    # Retouches de la relecture (D-468) : l'e-mail du demandeur seul sur sa ligne ; le nom du
    # contact prend plus de place que son téléphone, à côté de lui, et le numéro se lit en entier ;
    # le libellé du logement suit la nature.
    kind, email = (page.locator(f"#id_requester_{field}").bounding_box() for field in BELOW)
    assert email["y"] > kind["y"] + kind["height"], "l'e-mail suit le type et le téléphone"
    page.evaluate(REAL_LETTERS)
    # « Administration publique » se lit en entier : le téléphone passe dessous (R05-10).
    kind = page.locator("#id_requester_kind")
    kind.select_option("administration")
    below = page.locator("#id_requester_phone").bounding_box()
    assert below["y"] > kind.bounding_box()["y"] + kind.bounding_box()["height"]
    number = page.locator("#id_contact_phone")
    number.fill("079 000 00 08")
    name, phone = (page.locator(f"#id_contact_{field}").bounding_box() for field in BESIDE)
    assert name["width"] > 1.3 * phone["width"], (name, phone)
    assert abs(phone["y"] - name["y"]) < 1, (name, phone)
    assert number.evaluate("el => el.scrollWidth <= el.clientWidth"), "le numéro est coupé"
    # Le libellé porte les deux mots, l'un caché par la feuille de style : le nom lu par un lecteur
    # d'écran (nom accessible) ne garde que le mot montré, ce que ``get_by_label`` ne voit pas.
    designation = page.locator("#id_designation")
    expect(designation).to_have_accessible_name("N° ou nom du logement")
    page.get_by_label("Partie commune", exact=True).check()
    expect(designation).to_have_accessible_name("Emplacement")
