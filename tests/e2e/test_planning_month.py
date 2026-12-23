"""Planning par mois et par jour, au téléphone puis au bureau (T027 ; US1 à US5, SC-001, SC-002).

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py ; ``seed_demo_planning``
ajoute 8 intervenants fictifs et 300 rendez-vous fictifs dans le mois en cours : avec les deux
techniciens de ``seed_demo``, 10 intervenants (SC-002). L'absence saisie ici est retirée à la
fin : les autres parcours ne la voient pas.
"""

import gzip
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout, menu, section_tab

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
# « 4G lente » (D-042), comme tests/e2e/test_field.py.
SLOW_4G = {
    "offline": False,
    "latency": 150,
    "downloadThroughput": 1638.4 * 1024 / 8,
    "uploadThroughput": 750 * 1024 / 8,
}
SCREEN_BUDGET_MS = 2000  # SC-002
HOURS_PHONE_MAX_PX = 2500  # horaires de l'entreprise au téléphone, autres jours repliés
WORKER = "Alix Arve"  # intervenant fictif de seed_demo_planning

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
    """Libellé exact ; Django ajoute « : » en français."""
    return re.compile(rf"^{re.escape(text)}\s*:?$")


def _login(page: Page, username: str) -> None:
    page.goto(f"{BASE_URL}/connexion/")
    page.get_by_label(_label("Identifiant")).fill(username)
    page.get_by_label(_label("Mot de passe")).fill(DEMO_PASSWORD)
    page.get_by_role("button", name="Se connecter").click()
    home = page.get_by_role("heading", name=re.compile("^(Bonjour|Tableau de bord)"))
    expect(home).to_be_visible()


def _logout(page: Page) -> None:
    logout(page)


def _no_horizontal_scroll(page: Page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def _accessible(page: Page) -> None:
    """Aucune violation grave ou critique d'axe-core sur l'écran affiché (research.md R11)."""
    results = Axe().run(page)
    serious = [v for v in results.response["violations"] if v["impact"] in {"serious", "critical"}]
    assert not serious, results.generate_report()


def _checked(page: Page) -> None:
    assert _no_horizontal_scroll(page)
    _accessible(page)


def _today() -> str:
    return datetime.now(ZoneInfo("Europe/Zurich")).date().isoformat()


def _tab(page: Page, name: str) -> None:
    page.get_by_role("navigation", name="Vues du planning").get_by_role(
        "link", name=name, exact=True
    ).click()


def _load_time(page: Page, url: str) -> float:
    """Temps de chargement tel qu'en ligne : Caddy y compresse les pages (``encode zstd gzip`` du
    Caddyfile), pas le serveur des essais. Le temps des octets en trop, au débit simulé, est donc
    ôté (D-857) ; tout le reste, feuille, scripts et police, est déjà compressé et compté."""
    body = page.goto(url).body()
    page.wait_for_function("() => performance.getEntriesByType('navigation')[0]?.loadEventEnd > 0")
    loaded = page.evaluate("() => performance.getEntriesByType('navigation')[0].loadEventEnd")
    extra = len(body) - len(gzip.compress(body))
    print(f"{url} : {loaded:.0f} ms, page de {len(body)} octets, {extra} de trop")
    return loaded - extra / SLOW_4G["downloadThroughput"] * 1000


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_month_day_absences_and_hours(page: Page, screen: str):
    # La Direction coche les jours ouverts, saisit une seule fois leurs horaires, puis le samedi
    # matin à part (FR-016, retour de JP du 14.12.2026), et confirme les absences ; un second
    # passage retrouve les mêmes valeurs, d'où « Aucune modification. ».
    _login(page, "direction.demo")
    section_tab(page, "Paramètres", "Horaires", "Paramètres")
    for day in ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi"):
        page.get_by_role("checkbox", name=day, exact=True).check()
    usual = page.get_by_role("group", name="Horaires habituels")
    for label, value in (
        ("Début du matin", "07:30"),
        ("Fin du matin", "12:00"),
        ("Début de l'après-midi", "13:00"),
        ("Fin de l'après-midi", "17:00"),
    ):
        usual.get_by_label(_label(label)).fill(value)
    saturday = page.locator("details").filter(has=page.locator("summary", has_text="Samedi"))
    if not saturday.evaluate("details => details.open"):
        saturday.locator("summary").click()
    saturday.get_by_label(_label("Début du matin")).fill("08:00")
    saturday.get_by_label(_label("Fin du matin")).fill("12:00")
    page.get_by_label(re.compile("^Les absences de l'équipe sont saisies")).check()
    _checked(page)
    if screen == "telephone":
        # Les autres jours restent repliés : la page reste courte (3080 px avant, sept blocs).
        height = page.evaluate("() => document.documentElement.scrollHeight")
        print("Horaires au téléphone, hauteur en px :", height)
        assert height <= HOURS_PHONE_MAX_PX, f"Page des horaires trop haute : {height} px"
    page.get_by_role("button", name="Enregistrer").click()
    expect(
        page.get_by_text(re.compile("^(Horaires enregistrés\\s: .+|Aucune modification)\\.$"))
    ).to_be_visible()
    expect(page.get_by_text("Horaires non renseignés")).to_have_count(0)
    _logout(page)

    # SC-001 : depuis le menu, « Planning » puis le jour : deux gestes (au téléphone, l'onglet
    # « Planning » en bas de l'écran ; le tiroir du menu y mène aussi).
    _login(page, "bureau.demo")
    if screen == "telephone":
        page.locator(".tabbar").get_by_role("link", name="Planning", exact=True).click()
    else:
        menu(page).get_by_role("link", name="Planning", exact=True).click()
    expect(page.locator("table.month")).to_be_visible()
    expect(page.locator(".legend")).to_contain_text(WORKER)
    _checked(page)
    page.locator("td.today a.day-link").click()
    expect(page.get_by_role("heading", name="Rendez-vous")).to_be_visible()
    expect(page.locator("ol.appointments > li").first).to_be_visible()
    expect(page.locator(".availability")).to_contain_text(WORKER)
    expect(page.get_by_text("Horaires non renseignés")).to_have_count(0)
    _checked(page)

    # Une absence l'après-midi, depuis le jour : la date est déjà remplie (SC-006).
    page.get_by_role("link", name="Ajouter une absence").click()
    # R-33 et R-118 : la saisie s'ouvre par « Ajouter une absence » ; venue d'un jour, ouverte.
    expect(page.locator("section.add-absence > h2")).to_have_text("Ajouter une absence")
    expect(page.get_by_label(_label("Premier jour"))).to_have_value(_today())
    page.get_by_label(_label("Intervenant")).select_option(label=WORKER)
    page.get_by_label("Après-midi", exact=True).check()
    page.get_by_label("Formation", exact=True).check()
    _checked(page)
    page.get_by_role("button", name="Enregistrer l'absence").click()
    expect(page.get_by_text("Absence enregistrée.")).to_be_visible()
    _tab(page, "Jour")
    expect(page.locator(".availability")).to_contain_text("Absent l'après-midi")
    # Jamais le motif au planning (recette R28-8, D-830).
    expect(page.locator(".availability")).not_to_contain_text("ormation")
    _tab(page, "Semaine")
    expect(page.locator("table.planning")).to_contain_text(WORKER)
    _tab(page, "Absences")
    # Encadré de confirmation (D-392) : « Annuler » le referme sans rien retirer, puis on confirme.
    remove = page.locator("summary", has_text=f"l'absence d'{WORKER}")
    confirm = page.get_by_role("button", name=re.compile(rf"^Retirer l'absence d'{WORKER}"))
    remove.click()
    expect(page.locator("details.remove[open] p")).to_contain_text(f"Retirer l'absence d'{WORKER}")
    page.locator("details.remove[open]").get_by_role("link", name="Annuler").click()
    expect(page.locator("details.remove[open]")).to_have_count(0)
    expect(remove).to_be_focused()  # refermé par le script, sans recharger la page
    remove.click()
    confirm.click()
    expect(page.get_by_text("Absence retirée.")).to_be_visible()
    expect(remove).to_have_count(0)

    # « 4G lente » : le mois et le jour en moins de 2 secondes, avec 10 intervenants (SC-002).
    cdp = page.context.new_cdp_session(page)
    cdp.send("Network.enable")
    cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
    cdp.send("Network.emulateNetworkConditions", SLOW_4G)
    screens = [f"{BASE_URL}/planning/mois/", f"{BASE_URL}/planning/jour/"]
    times = {url: _load_time(page, url) for url in screens}
    cdp.detach()
    shown = {url[len(BASE_URL) :]: round(ms) for url, ms in times.items()}
    print("4G lente, ms par écran :", shown)
    slow = {url: round(ms) for url, ms in times.items() if ms >= SCREEN_BUDGET_MS}
    # gstack-timing-ok: le budget de temps est le critère SC-002 lui-même (environ 490 ms mesurés).
    assert not slow, f"Écrans trop lents en 4G lente (ms) : {slow}"
    _logout(page)

    # Le technicien est refusé partout, et « Mon planning » ne parle d'aucune absence (FR-021).
    _login(page, "technicien.demo")
    # Son entrée « Planning » mène à son propre planning (D-144), jamais à celui du bureau.
    expect(menu(page).locator('a[href^="/planning/"]')).to_have_count(0)
    for path in (
        "/planning/mois/",
        "/planning/jour/",
        "/planning/absences/",
        "/reglages/horaires/",
    ):
        response = page.goto(f"{BASE_URL}{path}")
        assert response is not None and response.status == 403, path
    page.goto(f"{BASE_URL}/")
    expect(page.locator("main")).not_to_contain_text("bsen")
    _logout(page)
