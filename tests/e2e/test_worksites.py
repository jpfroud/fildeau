"""Un chantier de bout en bout (lot F5, spec 011, T041, T059, T060).

Trois des cinq critères du lot : les étapes au planning de chaque intervenant de son équipe
(semaine, jour « Sur chantier », repère du mois, sa semaine « Étape n sur 3 ») et le chantier
dans son onglet « Chantiers » ; le rappel sans photo quand une étape se termine ; « À facturer »
jusqu'à la référence de la facture. Le retard et les prix ont leurs tests d'intégration (T017,
T029, T033) ; ici, l'intervenant ne voit en plus ni le client, ni le devis. Chaque écran du lot
passe axe-core, et sans défilement horizontal à 320 px au téléphone (SC-006).

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py : chaque passage invente
son propre chantier, les deux formats d'écran partageant la même base.
"""

import os
import re
import secrets
import string
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

from tests.e2e.shell import logout, menu, section_tab

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
NUMBER = re.compile(r"/chantiers/(CH-\d{4}-\d{3,})/$")
TEAM = ("Démo Technicien", "Démo Technicien 2")
PHONE = {"width": 390, "height": 844}
NARROW = {"width": 320, "height": 700}
WEEKS_SEARCHED = 4

VIEWPORTS = [
    pytest.param("telephone", marks=pytest.mark.browser_context_args(viewport=PHONE)),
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


def _no_horizontal_scroll(page: Page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def _accessible(page: Page) -> None:
    """Aucune violation grave ou critique d'axe-core sur l'écran affiché (research.md R11)."""
    results = Axe().run(page)
    serious = [v for v in results.response["violations"] if v["impact"] in {"serious", "critical"}]
    assert not serious, results.generate_report()


def _fits_narrow(page: Page) -> None:
    """Aucun défilement horizontal sur le plus petit téléphone (320 px), puis retour à 390."""
    page.set_viewport_size(NARROW)
    assert _no_horizontal_scroll(page)
    page.set_viewport_size(PHONE)


def _next_monday() -> date:
    """Lundi prochain (heure suisse) : l'étape commence après aujourd'hui, quel que soit le jour."""
    today = datetime.now(ZoneInfo("Europe/Zurich")).date()
    return today + timedelta(days=7 - today.weekday())


def _worksites(page: Page) -> None:
    """« Chantiers » : onglet du bas du terrain au téléphone (lot F5), entrée du menu sinon."""
    tab = page.locator(".tabbar").get_by_role("link", name="Chantiers", exact=True)
    if tab.is_visible():
        tab.click()
    else:
        menu(page).get_by_role("link", name="Chantiers", exact=True).click()
    expect(page.get_by_role("heading", name="Chantiers", exact=True)).to_be_visible()


def _create(page: Page, token: str, name: str) -> str:
    _worksites(page)
    page.locator("main").get_by_role("link", name="Nouveau chantier").click()
    expect(page.get_by_role("heading", name="Nouveau chantier")).to_be_visible()
    page.get_by_label(_label("Nom du chantier")).fill(name)
    page.get_by_label(_label("Nom ou raison sociale")).fill(f"Famille {token}")
    page.locator("#id_requester_kind").select_option("regie")
    page.get_by_label(_label("Rue")).fill(f"Chemin {token}")
    page.get_by_label(_label("N°")).fill("3")
    page.get_by_label(_label("NPA")).fill("1000")
    page.get_by_label(_label("Localité")).fill("Exempleville")
    page.get_by_label(_label("Référence du devis (bexio)")).fill(f"DEV-{token}")
    page.get_by_label(_label("Montant du devis (CHF)")).fill("45000")
    for member in TEAM:
        page.get_by_label(member, exact=True).check()
    _accessible(page)
    page.get_by_role("button", name="Créer le chantier").click()
    expect(page).to_have_url(NUMBER)
    number = NUMBER.search(page.url).group(1)
    expect(page.get_by_text(f"Chantier {number} créé.")).to_be_visible()
    return number


def _add_step(page: Page, label: str, start: date, end: date) -> None:
    page.get_by_role("link", name="Ajouter une étape").click()
    expect(page.get_by_role("heading", name="Nouvelle étape")).to_be_visible()
    page.get_by_label(_label("Libellé de l'étape")).fill(label)
    page.get_by_label(_label("Début")).fill(start.isoformat())
    page.get_by_label(_label("Fin")).fill(end.isoformat())
    for member in TEAM:
        page.get_by_label(member, exact=True).check()
    page.get_by_role("button", name="Ajouter l'étape").click()
    expect(page.get_by_text(f"Étape « {label} » ajoutée.")).to_be_visible()


def _bars_week(page: Page, first: date, bar: re.Pattern) -> None:
    """La semaine du bureau où l'étape occupe un jour : la première des semaines qu'elle couvre
    sans fermeture complète (une fermeture de l'entreprise n'est jamais « occupée », D-271)."""
    for week in range(WEEKS_SEARCHED):
        page.goto(f"{BASE_URL}/planning/?semaine={(first + timedelta(weeks=week)).isoformat()}")
        if page.locator(".planning").get_by_role("link", name=bar).count():
            return
    pytest.fail("Aucune barre verte de l'étape au planning du bureau.")


def _screen_ok(page: Page, path: str, screen: str) -> None:
    """Un écran du lot : axe-core sans violation grave, aucun défilement horizontal (320 px
    compris au téléphone)."""
    page.goto(f"{BASE_URL}{path}")
    expect(page.locator("main")).to_be_visible()
    assert _no_horizontal_scroll(page), path
    _accessible(page)
    if screen == "telephone":
        _fits_narrow(page)


def _on_site_day(page: Page, first: date, line: str) -> date:
    """Le premier jour, dès le lundi, que le jour du planning dit « Sur chantier » pour l'étape
    (un jour fermé ne l'est jamais, D-271)."""
    for offset in range(WEEKS_SEARCHED * 7):
        day = first + timedelta(days=offset)
        page.goto(f"{BASE_URL}/planning/jour/?jour={day.isoformat()}")
        if page.get_by_text(line).count():
            return day
    pytest.fail("Aucun jour « Sur chantier » pour l'étape au planning du bureau.")


def _invoice_box(page: Page) -> None:
    section_tab(page, "Interventions", "À facturer")
    expect(
        page.get_by_role("heading", name=re.compile(r"^Chantiers terminés \(\d+\)$"))
    ).to_be_visible()


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_a_worksite_from_its_steps_to_its_invoice(page: Page, screen: str):
    token = "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))
    name = f"Villa {token}"
    step = f"Pose {token}"
    first = _next_monday()
    last = first + timedelta(weeks=WEEKS_SEARCHED - 1, days=4)
    bar = re.compile(re.escape(f"{name} – {step}"))

    # Le bureau crée le chantier, son équipe et trois étapes : deux couvrent quatre semaines.
    _login(page, "bureau.demo")
    number = _create(page, token, name)
    _add_step(page, step, first, last)
    _add_step(page, f"Colonnes {token}", first, last)
    _add_step(page, f"Finitions {token}", last, last)
    expect(page.locator(".ws-head")).to_contain_text("En préparation")
    assert _no_horizontal_scroll(page)
    _accessible(page)
    if screen == "telephone":
        _fits_narrow(page)
    sheet = f"/chantiers/{number}/"
    for path in (
        "/chantiers/",
        "/chantiers/?etat=tous",
        f"{sheet}?onglet=photos",
        f"{sheet}?onglet=plans",
        f"{sheet}?onglet=documents",
        f"{sheet}modifier/",
        f"{sheet}etapes/nouvelle/",
        f"{sheet}photos/ajouter/",
        f"{sheet}observations/nouvelle/",
        f"{sheet}documents/ajouter/",
        "/",
    ):
        _screen_ok(page, path, screen)

    # Une barre verte sur la ligne de chacun des deux intervenants (FR-020).
    _bars_week(page, first, bar)
    for member in TEAM:
        row = page.locator(".planning tbody tr").filter(
            has=page.get_by_role("rowheader", name=member, exact=True)
        )
        expect(row.get_by_role("link", name=bar).first).to_be_visible()
    assert _no_horizontal_scroll(page)
    _accessible(page)

    # Au jour : « Sur chantier », jamais « Disponible » (FR-021) ; au mois : le repère vert.
    day = _on_site_day(page, first, f"Sur chantier : {name} – {step}")
    _screen_ok(page, f"/planning/jour/?jour={day.isoformat()}", screen)
    _screen_ok(page, f"/planning/mois/?mois={day:%Y-%m}", screen)
    expect(page.get_by_text("Repère vert : sur chantier.")).to_be_attached()
    assert page.locator("a.day-link .ws-chip").count() >= 1
    logout(page)

    # Chacun le trouve dans son onglet « Chantiers », sans le client ni le devis (D-221).
    for username in ("technicien2.demo", "technicien.demo"):
        _login(page, username)
        _worksites(page)
        page.locator("main").get_by_role("link", name=re.compile(re.escape(name))).click()
        expect(page).to_have_url(re.compile(rf"/chantiers/{number}/$"))
        expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()
        for hidden in (f"Famille {token}", f"DEV-{token}", "45 000", "45000", "CHF"):
            expect(page.get_by_text(hidden)).to_have_count(0)
        assert _no_horizontal_scroll(page)
        _accessible(page)
        # Sa semaine : les cartes vertes « Étape n sur 3 » (s1-07) ; son accueil.
        _screen_ok(page, f"/mes-interventions/semaine/?semaine={day.isoformat()}", screen)
        cards = page.locator(".ws-job").filter(has_text=name)
        expect(cards.filter(has_text="Étape 1 sur 3").first).to_be_visible()
        expect(cards.filter(has_text="Étape 2 sur 3").first).to_be_visible()
        _screen_ok(page, "/", screen)
        _screen_ok(page, "/chantiers/", screen)
        if username == "technicien2.demo":
            logout(page)
    page.goto(f"{BASE_URL}{sheet}")

    # Le premier les termine sans photo : rappel, sans blocage (FR-012) ; le chantier est terminé.
    for rank, label in enumerate((step, f"Colonnes {token}", f"Finitions {token}"), start=1):
        page.get_by_role("button", name=f"Terminer l'étape {rank}").click()
        expect(page.get_by_role("heading", name="Étape sans photo")).to_be_visible()
        if rank == 1:
            _accessible(page)
        page.get_by_role("button", name="Terminer quand même").click()
        expect(page.get_by_text(f"Étape « {label} » terminée.")).to_be_visible()
    expect(page.locator(".ws-head")).to_contain_text("Terminé")
    if screen == "telephone":
        _fits_narrow(page)
    logout(page)

    # « À facturer » le montre au bureau jusqu'à la référence de sa facture (FR-060).
    _login(page, "bureau.demo")
    _invoice_box(page)
    box = page.locator(".ws-to-invoice")
    box.get_by_role("link", name=re.compile(re.escape(name))).click()
    expect(page).to_have_url(re.compile(rf"/chantiers/{number}/$"))
    page.get_by_label(_label("Référence de la facture (bexio)")).fill(f"FA-{token}")
    page.get_by_role("button", name="Enregistrer la référence").click()
    expect(page.get_by_text(f"Chantier {number} facturé (FA-{token}).")).to_be_visible()
    _invoice_box(page)
    expect(box.get_by_role("link", name=re.compile(re.escape(name)))).to_have_count(0)
    assert _no_horizontal_scroll(page)
    _accessible(page)
    logout(page)
