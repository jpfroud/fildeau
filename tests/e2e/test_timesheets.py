"""Les heures de bout en bout (lot F6, spec 015, T042).

- Au bureau : « Employés », tuile « Heures », la semaine de tous, puis la fiche d'une personne et
  l'export du mois, téléchargé et relu (vraies dates en première colonne, heures en nombres).
- Au téléphone : « Mes heures », des heures supplémentaires notées et une demande de correction,
  avec le pire cas des mots longs, puis retirées ; jamais un mot réservé au bureau.
- Le chronomètre commun à deux : « Démarrée par … », puis « Terminer » pour les deux.
- La validation : la Direction valide la semaine passée, la saisie y est refusée, puis elle la
  rouvre, au journal de la semaine.
- Chaque écran passe axe-core ; au clavier, la semaine de tous mène à une fiche et « Mes heures »
  au formulaire (FR-037) ; aucun défilement horizontal à 320 px avec le pire cas fixe.

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py. Ce fichier passe après
tests/e2e/test_planning_month.py, qui saisit les horaires de l'entreprise : les parcours d'avant
gardent un serveur sans horaires ; seul, il les saisit lui-même, avec les mêmes valeurs. Le
canton et la date d'entrée de l'intervenant, que la validation demande (les comptes fictifs sont
créés le jour du passage), ne valent que le temps de ce test, puis reviennent comme avant : les
autres parcours gardent leurs règles (comme tests/e2e/test_leave.py). Chaque passage invente ses
propres demandes ; les heures sont saisies en durée, pour ne jamais chevaucher celles d'un
passage précédent (D-036). Les totaux exacts d'une semaine fictive (chantier, urgence de jour,
urgence de nuit, congé, férié) sont vérifiés par tests/timesheets/test_rules.py.
"""

import csv
import io
import os
import re
import secrets
import string
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from openpyxl import load_workbook
from playwright.sync_api import Locator, Page, expect

from tests.e2e.shell import menu, section_tab
from tests.e2e.test_field import _message, _open
from tests.e2e.test_planning import (
    _accessible,
    _label,
    _login,
    _logout,
    _new_request,
    _no_horizontal_scroll,
    _plan,
)
from tests.e2e.test_worksites import SIDEWAYS, WIDE

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
DEMO_PASSWORD = os.environ.get("FILDEAU_DEMO_PASSWORD", "")
REQUIRED = os.environ.get("E2E_REQUIRED") == "1"
PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 800}
NARROW = {"width": 320, "height": 700}
TECHNICIAN, COLLEAGUE, DIRECTION = "Démo Technicien", "Démo Technicien 2", "Démo Direction"
COLUMNS = ["Date", "Jour", "Type", "Journée de base", "Hors des heures"]
HOURS_MISSING = "Les horaires de l'entreprise ne sont pas saisis"
# Entrée en fonction de l'intervenant le temps de la validation : bien avant la semaine passée.
OLD_START = date(2020, 1, 6)
LOCKED = re.compile(
    rf"^La semaine du .+ de {TECHNICIAN} est validée : rien n'est enregistré\. "
    r"Demandez une correction depuis « Mes heures »\.$"
)
# Ce qu'un technicien ne voit jamais (FR-021), cherché dans chacune de ses pages.
OFFICE_ONLY = (
    "Durée comptée",
    "Heures facturables",
    "Dépassement",
    "À facturer",
    "CHF",
    "Heures jusqu'à maintenant",
)
VIEWPORTS = [
    pytest.param("telephone", marks=pytest.mark.browser_context_args(viewport=PHONE)),
    pytest.param("bureau", marks=pytest.mark.browser_context_args(viewport=DESKTOP)),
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


def _token() -> str:
    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(8))


def _today() -> date:
    """Jour du serveur (Europe/Zurich)."""
    return datetime.now(ZoneInfo("Europe/Zurich")).date()


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _checked(page: Page) -> None:
    assert _no_horizontal_scroll(page), page.url
    _accessible(page)


def _narrow(page: Page) -> None:
    """L'écran affiché à 320 px : aucun défilement horizontal (ce qui dépasse, sinon)."""
    page.set_viewport_size(NARROW)
    page.reload()
    expect(page.locator("main")).to_be_visible()
    assert _no_horizontal_scroll(page), (page.url, page.evaluate(SIDEWAYS))


def _no_office_word(page: Page) -> None:
    text = page.locator("body").inner_text()
    found = [word for word in OFFICE_ONLY if word in text]
    assert not found, (page.url, found)


def _tab_to(page: Page, target: Locator, limit: int = 80) -> None:
    """Au clavier : tabulation jusqu'à ``target``, puis Entrée (FR-037)."""
    for _ in range(limit):
        page.keyboard.press("Tab")
        if target.evaluate("element => element === document.activeElement"):
            page.keyboard.press("Enter")
            return
    pytest.fail(f"Pas atteint au clavier sur {page.url}.")


def _download(page: Page, link: str, folder) -> tuple[str, bytes]:
    with page.expect_download() as started:
        page.get_by_role("link", name=link).click()
    download = started.value
    target = folder / download.suggested_filename
    download.save_as(target)
    return download.suggested_filename, target.read_bytes()


def _row(page: Page, name: str) -> Locator:
    """La rangée de ``name`` dans la semaine de tous (« Démo Technicien 2 » n'y répond pas)."""
    title = page.locator(".person-title", has_text=re.compile(rf"^{re.escape(name)}$"))
    return page.locator("ul.ts-people a.person").filter(has=title)


def _week_of_all(page: Page) -> None:
    """« Employés », puis la tuile « Heures » (s1-16) : la semaine de tous, la passée."""
    menu(page).get_by_role("link", name="Employés", exact=True).click()
    page.locator("a.staff-tile", has_text="Heures").click()
    expect(page.get_by_role("heading", name="Heures", exact=True)).to_be_visible()


def _sheet_heading(page: Page, name: str) -> None:
    expect(page.get_by_role("heading", name=f"Heures de {name}", exact=True)).to_be_visible()


def _person_pk(page: Page, name: str) -> int:
    page.goto(f"{BASE_URL}/heures/")
    href = _row(page, name).get_attribute("href") or ""
    return int(re.search(r"/heures/(\d+)/", href).group(1))


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_the_office_reads_the_week_a_sheet_and_exports_the_month(page: Page, screen: str, tmp_path):
    _login(page, "bureau.demo")
    _week_of_all(page)
    people = page.locator("ul.ts-people")
    expect(people).to_contain_text(TECHNICIAN)
    expect(people).to_contain_text(COLLEAGUE)
    # Le bureau lit les semaines, la Direction les valide (FR-012).
    expect(page.get_by_role("button", name=re.compile("^Valider"))).to_have_count(0)
    _checked(page)
    if screen == "telephone":
        _narrow(page)
        page.set_viewport_size(PHONE)

    # Au clavier, la rangée d'une personne mène à sa fiche des heures (FR-037).
    _tab_to(page, _row(page, TECHNICIAN))
    _sheet_heading(page, TECHNICIAN)
    expect(page.locator(".ts-month")).to_contain_text("Heures – ")
    expect(page.get_by_role("heading", name="Historique de la semaine")).to_be_visible()
    _checked(page)

    # L'export du mois (FR-033) : de vraies dates, des heures en nombres, puis le total.
    name, content = _download(page, "Exporter en tableur (.xlsx)", tmp_path)
    assert re.fullmatch(r"heures-\d{4}-\d{2}\.xlsx", name), name
    sheet = load_workbook(io.BytesIO(content)).active
    rows = list(sheet.iter_rows(values_only=True))
    assert list(rows[0][:5]) == COLUMNS
    assert isinstance(rows[1][0], datetime) and rows[1][0].day == 1
    assert sheet["A2"].number_format == "DD.MM.YYYY"
    assert all(isinstance(value, int | float) for value in rows[1][3:9])
    assert rows[-1][0] == "Total du mois"
    name, content = _download(page, "Exporter en CSV", tmp_path)
    assert re.fullmatch(r"heures-\d{4}-\d{2}\.csv", name), name
    lines = content.decode("utf-8-sig").splitlines()
    assert lines[0].startswith('"Date";"Jour";"Type";"Journée de base"')
    assert re.match(r'^"01\.\d{2}\.\d{4}";', lines[1]), lines[1]
    if screen == "telephone":
        _narrow(page)
    _logout(page)


def test_the_technician_notes_hours_and_asks_for_a_correction(new_context):
    """« Mes heures » au téléphone, avec le pire cas des mots longs : à 320 px pour lui, pour le
    bureau (sa fiche) et pour la Direction (les demandes) ; tout est retiré à la fin."""
    today = _today()
    phone = new_context(viewport=PHONE).new_page()
    _login(phone, "technicien.demo")
    _no_office_word(phone)
    phone.goto(f"{BASE_URL}/profil/")
    phone.get_by_role("link", name="Mes heures", exact=True).click()
    expect(phone.get_by_role("heading", name="Mes heures", exact=True)).to_be_visible()
    _checked(phone)
    _no_office_word(phone)
    mine = phone.url

    # Au clavier, « Noter » mène au formulaire des heures supplémentaires (FR-037).
    note = f"{WIDE} {_token()}"
    _tab_to(phone, phone.get_by_role("link", name="Noter des heures supplémentaires"))
    expect(phone.get_by_role("heading", name="Noter des heures supplémentaires")).to_be_visible()
    _checked(phone)
    _no_office_word(phone)
    _narrow(phone)
    phone.set_viewport_size(PHONE)
    phone.get_by_label(_label("Jour")).fill(today.isoformat())
    phone.get_by_label(_label("Durée")).fill("0:15")
    phone.get_by_label(_label("Remarque")).fill(note)
    phone.get_by_role("button", name="Noter les heures").click()
    _message(phone, f"Heures supplémentaires notées : 15 min le {today:%d.%m.%Y}.")
    expect(phone.locator(".ts-overtime-list")).to_contain_text(note)

    message = f"{WIDE} {_token()}"
    phone.get_by_role("link", name="Demander une correction", exact=True).click()
    expect(phone.get_by_role("heading", name="Demander une correction")).to_be_visible()
    _checked(phone)
    _no_office_word(phone)
    _narrow(phone)
    phone.set_viewport_size(PHONE)
    phone.get_by_label(_label("Jour")).fill(today.isoformat())
    phone.get_by_label(_label("Ce qu'il faut corriger")).fill(message)
    phone.get_by_role("button", name="Envoyer la demande").click()
    _message(phone, f"Demande de correction du {today:%d.%m.%Y} envoyée à la Direction.")
    expect(phone.locator(".ts-requests")).to_contain_text(message)
    _checked(phone)
    _no_office_word(phone)
    _narrow(phone)

    # Le bureau lit ces heures dans sa fiche (semaine en cours), la Direction la demande.
    office = new_context(viewport=NARROW).new_page()
    _login(office, "bureau.demo")
    pk = _person_pk(office, TECHNICIAN)
    office.goto(f"{BASE_URL}/heures/{pk}/?semaine={_monday(today).isoformat()}")
    _sheet_heading(office, TECHNICIAN)
    expect(office.locator(".ts-overtime-list")).to_contain_text(note)
    _narrow(office)
    _accessible(office)
    boss = new_context(viewport=NARROW).new_page()
    _login(boss, "direction.demo")
    boss.goto(f"{BASE_URL}/heures/demandes/")
    expect(boss.locator(".ts-request-list")).to_contain_text(message)
    _narrow(boss)
    _accessible(boss)

    # Il retire sa demande, puis ses heures : rien ne reste de ce passage.
    phone.set_viewport_size(PHONE)
    phone.goto(mine)
    request = phone.locator(".ts-request", has_text=message)
    request.locator("summary").click()
    request.get_by_role("button", name=re.compile("^Confirmer le retrait")).click()
    _message(phone, "Demande de correction retirée.")
    entry = phone.locator(".ts-overtime-list > li", has_text=note)
    entry.locator("summary").click()
    entry.get_by_role("button", name=re.compile("^Confirmer le retrait")).click()
    _message(phone, "Heures supplémentaires retirées.")
    expect(phone.locator(".ts-overtime-list > li", has_text=note)).to_have_count(0)
    _no_office_word(phone)


def test_one_common_timer_for_two(new_context):
    """FR-024 : un seul chronomètre ; le collègue le voit, « Terminer » propose les mêmes heures
    à toute l'équipe, cochée."""
    token = _token()
    office = new_context(viewport=DESKTOP).new_page()
    first = new_context(viewport=PHONE).new_page()
    second = new_context(viewport=PHONE).new_page()
    _login(office, "bureau.demo")
    number = _new_request(office, token)
    day = _today().isoformat()
    _plan(office, number, slot="Toute la journée", check=[TECHNICIAN, COLLEAGUE], day=day)

    _login(first, "technicien.demo")
    _open(first, number)
    first.get_by_role("button", name="Démarrer").click()
    _message(first, re.compile(rf"^Intervention {number} démarrée à \d\d:\d\d\.$"))

    # Le bureau voit qui l'a démarré et depuis quand.
    office.goto(f"{BASE_URL}/interventions/{number}/")
    started_by = re.compile(rf"^Chronomètre démarré par {TECHNICIAN} à \d\d:\d\d\.$")
    expect(office.get_by_text(started_by).first).to_be_visible()

    # Le collègue le voit sur sa fiche, puis « Terminer » : les mêmes heures pour les deux.
    _login(second, "technicien2.demo")
    _open(second, number)
    started = re.compile(rf"^Démarrée par {TECHNICIAN} à \d\d:\d\d\.$")
    expect(second.locator(".job-note", has_text=started)).to_be_visible()
    _checked(second)
    _no_office_word(second)
    second.get_by_role("link", name="Terminer", exact=True).click()
    expect(second.get_by_role("heading", name="Saisir des heures")).to_be_visible()
    # Début repris du démarrage du collègue, fin à l'instant (D-263).
    resumed = f"Début repris de « Démarrer » ({TECHNICIAN}), fin à l'heure actuelle"
    expect(second.locator("p.notice", has_text=resumed)).to_be_visible()
    expect(second.get_by_label(f"{COLLEAGUE} (vous)")).to_be_checked()
    expect(second.get_by_label(TECHNICIAN, exact=True)).to_be_checked()
    _checked(second)
    _no_office_word(second)
    _narrow(second)
    second.set_viewport_size(PHONE)
    second.get_by_label(_label("Début")).fill("")
    second.get_by_label(_label("Fin")).fill("")
    second.get_by_label(_label("Ou une durée")).fill("0:15")
    second.get_by_role("button", name="Enregistrer les heures").click()
    _message(second, "Heures enregistrées.")

    # Pour les deux, et le chronomètre est arrêté.
    _open(first, number)
    expect(first.locator("#heures + ul")).to_contain_text("15 min")
    expect(first.locator(".job-note", has_text="Démarrée")).to_have_count(0)
    _no_office_word(first)
    office.reload()
    expect(office.get_by_text(re.compile("^Chronomètre démarré par"))).to_have_count(0)


def _ensure_company_hours(page: Page) -> None:
    """Les horaires de l'entreprise, s'ils manquent (ce fichier passé seul) : les mêmes que
    tests/e2e/test_planning_month.py, qui les trouve alors inchangés."""
    page.goto(f"{BASE_URL}/heures/")
    if page.locator(".ts-refusal", has_text=HOURS_MISSING).count() == 0:
        return
    section_tab(page, "Paramètres", "Horaires", "Horaires de l'entreprise")
    for day in ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi"):
        page.get_by_role("checkbox", name=day, exact=True).check()
    usual = page.get_by_role("group", name="Horaires habituels")
    for label, value in (
        ("Matin, de", "07:30"),
        ("Matin, à", "12:00"),
        ("Après-midi, de", "13:00"),
        ("Après-midi, à", "17:00"),
    ):
        usual.get_by_label(_label(label)).fill(value)
    saturday = page.locator("details").filter(has=page.locator("summary", has_text="Samedi"))
    if not saturday.evaluate("details => details.open"):
        saturday.locator("summary").click()
    saturday.get_by_label(_label("Matin, de")).fill("08:00")
    saturday.get_by_label(_label("Matin, à")).fill("12:00")
    page.get_by_label(re.compile("^Les absences de l'équipe sont saisies")).check()
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_text(re.compile("^Horaires enregistrés\\.$"))).to_be_visible()


def _set_canton(page: Page, value: str) -> str:
    """Choisit le canton (« » : pas encore choisi) ; rend celui d'avant."""
    section_tab(page, "Paramètres", "Jours fériés", "Paramètres")
    field = page.get_by_label(_label("Canton"))
    before = field.input_value()
    if before != value:
        field.select_option(value)
        page.get_by_role("button", name="Enregistrer", exact=True).click()
        expect(
            page.get_by_text("Canton enregistré : vérifiez la liste de ses jours fériés.")
        ).to_be_visible()
    return before


def _set_start(page: Page, pk: int, value: str) -> str:
    """Entrée en fonction d'un employé (« » : vide) ; rend celle d'avant."""
    page.goto(f"{BASE_URL}/employes/{pk}/modifier/")
    field = page.get_by_label(_label("Entrée en fonction"))
    before = field.input_value()
    if before != value:
        field.fill(value)
        page.get_by_role("button", name="Enregistrer la fiche").click()
        expect(page.get_by_text("Fiche enregistrée.")).to_be_visible()
    return before


@contextmanager
def _ready_to_validate(page: Page, pk: int, monday: date):
    """Horaires, canton et date d'entrée de l'intervenant que la validation demande ; le canton
    et la date d'entrée reviennent ensuite comme avant, même après un échec."""
    _ensure_company_hours(page)
    canton = _set_canton(page, "GE")
    start = ""
    try:
        start = _set_start(page, pk, OLD_START.isoformat())
        assert not start or date.fromisoformat(start) <= monday, start
        yield
    finally:
        _set_start(page, pk, start)
        _set_canton(page, canton)


def test_a_validated_week_is_locked_until_the_direction_reopens_it(new_context):
    """FR-012 à FR-016 : la Direction valide la semaine passée ; plus rien n'y change, même pour
    la personne, qui est renvoyée vers une demande de correction ; la Direction la rouvre, au
    journal de la semaine, et la saisie revient."""
    monday = _monday(_today()) - timedelta(days=7)
    boss = new_context(viewport=DESKTOP).new_page()
    _login(boss, "direction.demo")
    pk = _person_pk(boss, TECHNICIAN)
    with _ready_to_validate(boss, pk, monday):
        # La semaine passée compte sa journée de base depuis l'entrée en fonction.
        boss.goto(f"{BASE_URL}/heures/?semaine={monday.isoformat()}")
        row = _row(boss, TECHNICIAN)
        expect(row.locator(".person-role")).not_to_have_text(re.compile(r"^0 h"))
        expect(
            boss.get_by_role("button", name=re.compile("^Valider la semaine pour tous"))
        ).to_be_visible()
        _checked(boss)
        row.click()
        _sheet_heading(boss, TECHNICIAN)
        boss.get_by_role("button", name="Valider la semaine", exact=True).click()
        _message(boss, f"1 semaine validée : {TECHNICIAN}.")
        history = boss.locator(".ts-history")
        validated = rf"Validée le \d\d\.\d\d\.\d{{4}} à \d\d:\d\d par {DIRECTION}"
        expect(history).to_contain_text(re.compile(validated))
        expect(boss.get_by_role("button", name="Rouvrir la semaine")).to_be_visible()
        _checked(boss)

        # Le relevé exporté le dit, dans la colonne « Semaine validée ».
        response = boss.request.get(f"{BASE_URL}/heures/{pk}/mois.csv?mois={monday:%Y-%m}")
        assert response.ok
        rows = list(csv.reader(io.StringIO(response.text().lstrip("\ufeff")), delimiter=";"))
        line = next(row for row in rows if row[0] == f"{monday:%d.%m.%Y}")
        assert re.fullmatch(rf"Validée le \d\d\.\d\d\.\d{{4}} par {DIRECTION}", line[9]), line

        # La personne ne peut plus rien y noter : on la renvoie vers une demande de correction.
        phone = new_context(viewport=PHONE).new_page()
        _login(phone, "technicien.demo")
        phone.goto(f"{BASE_URL}/profil/heures/supplementaires/")
        phone.get_by_label(_label("Jour")).fill(monday.isoformat())
        phone.get_by_label(_label("Durée")).fill("0:15")
        phone.get_by_role("button", name="Noter les heures").click()
        expect(phone.locator(".errors p")).to_have_text(LOCKED)
        _checked(phone)
        _no_office_word(phone)

        # La Direction la rouvre : l'historique garde les deux gestes ; « Valider » revient.
        boss.reload()
        boss.get_by_role("button", name="Rouvrir la semaine").click()
        _message(boss, f"Semaine de {TECHNICIAN} rouverte : ses heures se corrigent de nouveau.")
        expect(history).to_contain_text(re.compile(validated))
        expect(history).to_contain_text(
            re.compile(rf"Rouverte le \d\d\.\d\d\.\d{{4}} à \d\d:\d\d par {DIRECTION}")
        )
        expect(boss.get_by_role("button", name="Valider la semaine", exact=True)).to_be_visible()
        _checked(boss)
