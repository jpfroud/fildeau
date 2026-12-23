"""Congés et fermetures : demande, décision de la Direction, planning (spec 010, T023).

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py. Le technicien demande
des vacances dans « Mes congés » ; la Direction les accepte depuis « Employés », tuile
« Congés / Vacances » ; le jour apparaît au planning comme absence « Congé », puis la
Direction retire le congé : les autres parcours ne le voient pas. Chaque écran prend sa propre
date : un passage interrompu ne gêne pas l'autre.
"""

import os
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout, menu, section_tab

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
WORKER = "Démo Technicien"  # technicien.demo de seed_demo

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
DAYS_AHEAD = {"telephone": 17, "bureau": 24}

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
    """Libellé exact ; Django ajoute « : » en français."""
    return re.compile(rf"^{re.escape(text)}\s*:?$")


def _login(page: Page, username: str) -> None:
    page.goto(f"{BASE_URL}/connexion/")
    page.get_by_label(_label("Identifiant")).fill(username)
    page.get_by_label(_label("Mot de passe")).fill(DEMO_PASSWORD)
    page.get_by_role("button", name="Se connecter").click()
    home = page.get_by_role("heading", name=re.compile("^(Bonjour|Tableau de bord)"))
    expect(home).to_be_visible()


def _checked(page: Page) -> None:
    """Pas de défilement horizontal, aucune violation grave d'axe-core (research.md R11)."""
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    results = Axe().run(page)
    serious = [v for v in results.response["violations"] if v["impact"] in {"serious", "critical"}]
    assert not serious, results.generate_report()


def _my_leave(page: Page) -> None:
    """« Mes congés » depuis « Profil » : onglet du bas au téléphone, menu du compte au bureau."""
    if page.viewport_size and page.viewport_size["width"] < 1024:
        page.locator(".tabbar").get_by_role("link", name="Profil", exact=True).click()
    else:
        page.locator(".account-chip").click()
        page.locator(".account-panel").get_by_role("link", name="Profil", exact=True).click()
    page.locator("main").get_by_role("link", name="Mes congés").click()
    expect(page.get_by_role("heading", name="Mes congés")).to_be_visible()


def _worker_day(page: Page):
    """Lignes du jour de l'intervenant (et non de « Démo Technicien 2 »)."""
    name = page.locator("strong", has_text=re.compile(rf"^{re.escape(WORKER)}$"))
    return page.locator(".availability > li").filter(has=name)


def _refusal_on_one_row(page: Page, request) -> None:
    """« Refuser » ouvre le motif ; ses deux boutons sont côte à côte, au téléphone comme à 820 px,
    où deux cartes se partagent l'écran ; à 320 px, s'ils ne tiennent pas, l'un sous l'autre et de
    même largeur. « Annuler » referme l'encadré."""
    size = page.viewport_size
    request.locator("summary", has_text="Refuser").click()
    confirm = request.get_by_role("button", name=re.compile("^Refuser la demande"))
    cancel = request.get_by_role("link", name="Annuler")
    for width in (320, 390, 820, 1280):
        page.set_viewport_size({"width": width, "height": 900})
        left, right = confirm.bounding_box(), cancel.bounding_box()
        if width == 320 and left["y"] != right["y"]:
            assert abs(left["width"] - right["width"]) <= 1, (width, left, right)
        else:
            assert abs(left["y"] - right["y"]) <= 1, (width, left, right)
            assert left["x"] + left["width"] < right["x"], (width, left, right)
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.set_viewport_size(size)
    cancel.click()
    expect(confirm).to_be_hidden()


def _weekday_ahead(days: int) -> date:
    day = datetime.now(ZoneInfo("Europe/Zurich")).date() + timedelta(days=days)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_leave_request_decision_and_planning(page: Page, screen: str):
    day = _weekday_ahead(DAYS_AHEAD[screen])
    when = f"Le {day:%d.%m.%Y}"

    # Le technicien demande une journée de vacances : « Profil », puis « Mes congés » (D-189).
    _login(page, "technicien.demo")
    _my_leave(page)
    _checked(page)
    page.get_by_role("link", name="Nouvelle demande de congé").click()
    expect(page.get_by_role("heading", name="Nouvelle demande de congé")).to_be_visible()
    page.get_by_label("Vacances", exact=True).check()
    page.get_by_label(_label("Premier jour")).fill(day.isoformat())
    page.get_by_label("Toute la journée", exact=True).check()
    _checked(page)
    page.get_by_role("button", name="Envoyer la demande").click()
    expect(
        page.get_by_text("Demande envoyée : elle attend la décision de la Direction.")
    ).to_be_visible()
    # La plus récente d'abord : un passage précédent sur la même base ne gêne pas.
    mine = page.locator(".emp-leave", has_text=when).first
    expect(mine.locator(".status")).to_have_text("En attente")
    logout(page)

    # La Direction l'accepte depuis « Employés », tuile « Congés / Vacances ».
    _login(page, "direction.demo")
    menu(page).get_by_role("link", name="Employés", exact=True).click()
    expect(page.get_by_role("heading", name="Employés", exact=True)).to_be_visible()
    expect(page.locator(".staff-list")).to_contain_text(WORKER)
    _checked(page)
    page.locator(".staff-tiles").get_by_role("link", name="Congés / Vacances").click()
    expect(page.get_by_role("heading", name=re.compile(r"^Demandes en attente"))).to_be_visible()
    _checked(page)
    request = page.locator(".emp-leave", has_text=when).filter(has_text=WORKER)
    _refusal_on_one_row(page, request)
    request.get_by_role("button", name=re.compile("^Accepter")).click()
    expect(page.get_by_text(re.compile(rf"^Congé de {WORKER} accepté, "))).to_be_visible()

    # Le jour est au planning : absence « Congé » de l'intervenant.
    page.goto(f"{BASE_URL}/planning/jour/?jour={day.isoformat()}")
    expect(_worker_day(page)).to_contain_text("(congé)")

    # La Direction retire le congé : il quitte le planning.
    page.goto(f"{BASE_URL}/conges/")
    accepted = page.locator(".emp-leave", has_text=when).filter(has_text=WORKER)
    accepted.locator("summary", has_text=re.compile("^Retirer le congé")).click()  # encadré (D-392)
    accepted.get_by_role("button", name=re.compile("^Retirer le congé")).click()
    withdrawn = re.compile(rf"^Congé de {WORKER} retiré, .*\s: il a quitté le planning\.$")
    expect(page.get_by_text(withdrawn)).to_be_visible()
    page.goto(f"{BASE_URL}/planning/jour/?jour={day.isoformat()}")
    expect(_worker_day(page)).not_to_contain_text("(congé)")
    logout(page)

    # Le technicien n'ouvre ni la liste des employés ni les congés des autres.
    _login(page, "technicien.demo")
    for path in ("/employes/", "/conges/", "/reglages/jours-feries/"):
        response = page.goto(f"{BASE_URL}{path}")
        assert response is not None and response.status == 403, path
    page.goto(f"{BASE_URL}/profil/conges/?annee={day.year}")
    mine = page.locator(".emp-leave", has_text=when).first
    expect(mine.locator(".status")).to_have_text("Retirée")
    logout(page)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_a_closure_is_closed_in_the_planning(page: Page, screen: str):
    # Une fermeture (comme un jour férié du canton) est « Fermé » au planning, jamais
    # « Disponible ». Le canton reste vide : les autres parcours gardent leurs règles.
    day = _weekday_ahead(DAYS_AHEAD[screen] + 10)
    label = f"Fermeture E2E {screen}"
    _login(page, "direction.demo")
    section_tab(page, "Paramètres", "Jours fériés", "Paramètres")
    _checked(page)
    page.get_by_label(_label("Premier jour")).fill(day.isoformat())
    page.get_by_label(_label("Libellé")).fill(label)
    page.get_by_role("button", name="Ajouter la fermeture").click()
    expect(
        page.get_by_text("Fermeture ajoutée : ces jours sont « Fermé » au planning.")
    ).to_be_visible()

    page.goto(f"{BASE_URL}/planning/jour/?jour={day.isoformat()}")
    expect(page.get_by_text(f"Entreprise fermée ce jour : {label}.")).to_be_visible()
    expect(_worker_day(page)).to_contain_text(f"Fermé · {label}")
    _checked(page)

    page.goto(f"{BASE_URL}/reglages/jours-feries/?annee={day.year}")
    page.locator("summary", has_text=f"la fermeture « {label} »").click()  # encadré (D-392)
    page.get_by_role("button", name=f"Retirer la fermeture « {label} »").click()
    expect(page.get_by_text("Fermeture retirée.")).to_be_visible()
    page.goto(f"{BASE_URL}/planning/jour/?jour={day.isoformat()}")
    expect(page.get_by_text(f"Entreprise fermée ce jour : {label}.")).to_have_count(0)
    logout(page)
