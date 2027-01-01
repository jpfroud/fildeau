"""Les heures de bout en bout (lot F6, spec 015, T042).

- Au bureau : « Employés », tuile « Heures », la semaine de tous, puis la fiche d'une personne et
  l'export du mois, téléchargé et relu (vraies dates en première colonne, heures en nombres).
- Au téléphone : « Mes heures », des heures supplémentaires notées et une demande de correction,
  avec le pire cas des mots longs, puis retirées ; jamais un mot réservé au bureau.
- Le chronomètre commun à deux : « Démarrée par … », puis « Terminer » pour les deux.
- La validation : la Direction valide la semaine passée, la saisie y est refusée, puis elle la
  rouvre, au journal de la semaine.
- Les autres écrans du lot (réponse de la Direction, heures supplémentaires notées par le bureau,
  carte « Heures – <mois> », jours de travail, durée comptée et dépassement) au téléphone et au
  bureau.
- Chaque écran passe axe-core ; au clavier, la semaine de tous mène à une fiche et « Mes heures »
  au formulaire (FR-037) ; aucun défilement horizontal à 320 px avec le pire cas fixe.

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py. Ce fichier passe après
tests/e2e/test_planning_month.py, qui saisit les horaires de l'entreprise : les parcours d'avant
gardent un serveur sans horaires ; seul, il les saisit lui-même, avec les mêmes valeurs. La
validation demande aussi un canton et la date d'entrée de l'intervenant (les comptes fictifs sont
créés le jour du passage). Le canton choisi ne s'efface plus (I-11, D-428) : il reste, avec tous
ses jours fériés décochés, donc aucun jour fermé ; la date d'entrée revient comme avant. Les
autres parcours gardent ainsi leurs règles (comme tests/e2e/test_leave.py). Chaque passage invente
ses propres demandes ; les heures sont saisies en durée, pour ne jamais chevaucher celles d'un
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

from tests.e2e.shell import menu, section_tab, type_duration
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
HOURS_MISSING = "Horaires de l'entreprise non saisis"
# Entrée en fonction de l'intervenant le temps de la validation : bien avant la semaine passée.
OLD_START = date(2020, 1, 6)
LOCKED = re.compile(
    rf"^La semaine du .+ de {TECHNICIAN} est validée\s: rien n'est enregistré\. "
    r"Demandez une correction depuis «\sMes heures\s»\.$"
)
# Ce qu'un technicien ne voit jamais (FR-021), cherché dans chacune de ses pages.
OFFICE_ONLY = (
    "Durée comptée",
    "Heures facturables",
    "Dépassement",
    "Durée à facturer",
    "de plus que prévu",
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
    return page.locator(".ts-people a.ts-person").filter(has=title)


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
    people = page.locator(".ts-people")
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
    name, content = _download(page, "Exporter vers Excel", tmp_path)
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
    type_duration(phone, "Durée", "", "15")
    phone.get_by_label(_label("Remarque (facultatif)")).fill(note)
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
    # Retirées, elles restent lisibles, barrées et sans « Retirer » (constat R43-2, D-841).
    expect(entry).to_have_class("is-removed")
    expect(entry.locator("summary")).to_have_count(0)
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
    type_duration(second, "Ou une durée", "", "15")
    second.get_by_role("button", name="Enregistrer les heures").click()
    # « Terminer » mène au rapport, la suite du travail (recette R10-1).
    _message(second, "Heures enregistrées. Il reste le rapport à envoyer.")

    # Pour les deux, et le chronomètre est arrêté.
    _open(first, number)
    expect(first.locator("#etat-heures")).to_have_text("30 min")  # 15 min chacun (T-E3)
    expect(first.locator(".job-note", has_text="Démarrée")).to_have_count(0)
    _no_office_word(first)
    office.reload()
    expect(office.get_by_text(re.compile("^Chronomètre démarré par"))).to_have_count(0)


def test_the_hours_page_reads_the_duration_and_the_lunch_break(new_context):
    """Recettes R10-6 et R10-7 : « Enregistrer les heures » collé en bas de l'écran du téléphone ;
    la durée se lit pendant la saisie ; une plage qui contient toute la pause de midi la dit et
    coche d'avance « Retirer la pause », que l'on peut décocher."""
    office = new_context(viewport=DESKTOP).new_page()
    phone = new_context(viewport={"width": 440, "height": 956}).new_page()
    _login(office, "direction.demo")  # elle seule règle les horaires, s'ils manquent
    _ensure_company_hours(office)
    _logout(office)
    _login(office, "bureau.demo")
    number = _new_request(office, _token())
    _plan(office, number, slot="Toute la journée", check=[TECHNICIAN], day=_today().isoformat())
    _login(phone, "technicien.demo")
    phone.goto(f"{BASE_URL}/mes-interventions/{number}/heures/")
    expect(phone.get_by_role("button", name="Enregistrer les heures")).to_be_in_viewport()
    monday = _today() - timedelta(days=_today().weekday())
    phone.get_by_label(_label("Jour")).fill(monday.isoformat())
    phone.get_by_label(_label("Début")).fill("11:00")
    phone.get_by_label(_label("Fin")).fill("14:00")
    expect(phone.get_by_text("Pause de 12:00 à 13:00 comprise", exact=True)).to_be_visible()
    pause = phone.get_by_role("checkbox", name="Retirer la pause (1 h)")
    expect(pause).to_be_checked()
    expect(phone.get_by_text("Durée à enregistrer : 2 h", exact=True)).to_be_visible()
    pause.uncheck()
    expect(phone.get_by_text("Durée à enregistrer : 3 h", exact=True)).to_be_visible()
    phone.get_by_label(_label("Fin")).fill("11:46")
    expect(phone.get_by_text("Pause de 12:00 à 13:00 comprise", exact=True)).to_be_hidden()
    expect(phone.get_by_text("Durée à enregistrer : 46 min", exact=True)).to_be_visible()
    # 12:00–13:00 pile : la pause n'est pas dépassée, rien n'est proposé (relecture).
    phone.get_by_label(_label("Début")).fill("12:00")
    phone.get_by_label(_label("Fin")).fill("13:00")
    expect(phone.get_by_text("Pause de 12:00 à 13:00 comprise", exact=True)).to_be_hidden()
    expect(phone.get_by_text("Durée à enregistrer : 1 h", exact=True)).to_be_visible()
    _no_office_word(phone)


def _ensure_company_hours(page: Page) -> None:
    """Les horaires de l'entreprise, s'ils manquent (ce fichier passé seul) : les mêmes que
    tests/e2e/test_planning_month.py, qui les trouve alors inchangés."""
    page.goto(f"{BASE_URL}/heures/")
    if page.locator(".notice", has_text=HOURS_MISSING).count() == 0:
        return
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
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_text(re.compile("^Horaires enregistrés\\s: .+\\.$"))).to_be_visible()


def _ensure_tracked(page: Page, monday: date) -> None:
    """« Heures suivies depuis le » : au plus tard ce lundi. Proposé au premier du mois, il
    tombait après la semaine passée dans les premiers jours de chaque mois."""
    section_tab(page, "Paramètres", "Horaires", "Paramètres")
    since = page.get_by_label(_label("Heures suivies depuis le"))
    if date.fromisoformat(since.input_value()) <= monday:
        return
    since.fill(monday.isoformat())
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_text(re.compile("^Horaires enregistrés\\s: .+\\.$"))).to_be_visible()


def _ensure_canton(page: Page) -> None:
    """Un canton, s'il manque : il ne s'effacera plus (I-11). Ses jours fériés, tous décochés,
    restent donc des jours de travail au planning des autres parcours."""
    section_tab(page, "Paramètres", "Jours fériés", "Paramètres")
    field = page.get_by_label(_label("Canton"))
    if field.input_value():
        return
    field.select_option("GE")
    page.get_by_role("button", name="Enregistrer", exact=True).click()
    expect(
        page.get_by_text("Canton enregistré : vérifiez la liste de ses jours fériés.")
    ).to_be_visible()
    closed = page.get_by_role("group", name="Jours fériés où l'entreprise est fermée")
    days = closed.get_by_role("checkbox").all()
    assert days
    for day in days:
        day.uncheck()
    page.get_by_role("button", name="Enregistrer", exact=True).click()
    expect(page.get_by_text("Jours fériés enregistrés.")).to_be_visible()


def _set_start(page: Page, pk: int, value: str) -> str:
    """Entrée en fonction d'un employé (« » : vide) ; rend celle d'avant."""
    page.goto(f"{BASE_URL}/employes/{pk}/modifier/")
    field = page.get_by_label(_label("Entrée en fonction (facultatif)"))
    before = field.input_value()
    if before != value:
        field.fill(value)
        page.get_by_role("button", name="Enregistrer la fiche").click()
        expect(page.get_by_text("Fiche enregistrée.")).to_be_visible()
    return before


@contextmanager
def _ready_to_validate(page: Page, pk: int, monday: date):
    """Horaires, début du suivi, canton et date d'entrée de l'intervenant que la validation
    demande ; la date d'entrée revient ensuite comme avant, même après un échec."""
    _ensure_company_hours(page)
    _ensure_tracked(page, monday)
    _ensure_canton(page)
    start = ""
    try:
        start = _set_start(page, pk, OLD_START.isoformat())
        assert not start or date.fromisoformat(start) <= monday, start
        yield
    finally:
        _set_start(page, pk, start)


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
            boss.get_by_role("link", name=re.compile("^Valider la semaine pour tous"))
        ).to_be_visible()
        _checked(boss)
        row.click()
        _sheet_heading(boss, TECHNICIAN)
        boss.get_by_role("button", name="Valider la semaine", exact=True).click()
        _message(boss, f"1 semaine validée : {TECHNICIAN}.")
        history = boss.locator(".ts-history")
        validated = rf"Validée le\s\d\d\.\d\d\.\d{{4}} à \d\d:\d\d par {DIRECTION}"
        expect(history).to_contain_text(re.compile(validated))
        expect(boss.get_by_role("button", name="Rouvrir la semaine")).to_be_visible()
        _checked(boss)

        # Le relevé exporté le dit, dans la colonne « Semaine validée ».
        response = boss.request.get(f"{BASE_URL}/heures/{pk}/mois.csv?mois={monday:%Y-%m}")
        assert response.ok
        rows = list(csv.reader(io.StringIO(response.text().lstrip("\ufeff")), delimiter=";"))
        line = next(row for row in rows if row[0] == f"{monday:%d.%m.%Y}")
        assert re.fullmatch(rf"Validée le\s\d\d\.\d\d\.\d{{4}} par {DIRECTION}", line[9]), line

        # La personne ne peut plus rien y noter : on la renvoie vers une demande de correction.
        phone = new_context(viewport=PHONE).new_page()
        _login(phone, "technicien.demo")
        phone.goto(f"{BASE_URL}/profil/heures/supplementaires/")
        phone.get_by_label(_label("Jour")).fill(monday.isoformat())
        type_duration(phone, "Durée", "", "15")
        phone.get_by_role("button", name="Noter les heures").click()
        expect(phone.locator(".errors p")).to_have_text(LOCKED)
        _checked(phone)
        _no_office_word(phone)

        # La Direction la rouvre : l'historique garde les deux gestes ; « Valider » revient.
        boss.reload()
        boss.get_by_role("button", name="Rouvrir la semaine").click()
        _message(
            boss,
            f"Semaine de {TECHNICIAN} rouverte : ses heures se corrigent de nouveau. La personne "
            "est prévenue.",
        )
        expect(history).to_contain_text(re.compile(validated))
        expect(history).to_contain_text(
            re.compile(rf"Rouverte le\s\d\d\.\d\d\.\d{{4}} à \d\d:\d\d par {DIRECTION}")
        )
        expect(boss.get_by_role("button", name="Valider la semaine", exact=True)).to_be_visible()
        _checked(boss)


def _screen(page: Page) -> None:
    """L'écran affiché au téléphone (390 × 844), puis au bureau (1280 × 800) : axe-core et aucun
    défilement horizontal ; à 320 px, aucun défilement horizontal non plus (SC-006, FR-037)."""
    for size in (PHONE, DESKTOP):
        page.set_viewport_size(size)
        page.reload()
        expect(page.locator("main")).to_be_visible()
        _checked(page)
    _narrow(page)
    page.set_viewport_size(DESKTOP)
    page.reload()


def test_the_other_hours_screens_at_both_sizes(new_context):
    """SC-006 sur les écrans du lot que les parcours d'avant ne montrent pas : la réponse de la
    Direction, lue ensuite dans « Mes heures » ; les heures supplémentaires notées par le bureau ;
    la fiche d'un employé avec sa carte « Heures – <mois> » et ses jours de travail ; la durée
    comptée, les heures facturables et le dépassement d'une intervention. Le collègue fait la
    demande : celle de l'intervenant est retirée plus haut, et une seule attend par jour."""
    today = _today()
    question = f"{WIDE} {_token()}"
    colleague = new_context(viewport=DESKTOP).new_page()
    _login(colleague, "technicien2.demo")
    colleague.goto(f"{BASE_URL}/profil/heures/correction/")
    colleague.get_by_label(_label("Jour")).fill(today.isoformat())
    colleague.get_by_label(_label("Ce qu'il faut corriger")).fill(question)
    colleague.get_by_role("button", name="Envoyer la demande").click()
    _message(colleague, f"Demande de correction du {today:%d.%m.%Y} envoyée à la Direction.")

    # La Direction répond depuis la liste des demandes.
    boss = new_context(viewport=DESKTOP).new_page()
    _login(boss, "direction.demo")
    boss.goto(f"{BASE_URL}/heures/demandes/")
    expect(boss.locator(".ts-request-list")).to_contain_text(question)
    _screen(boss)
    asked = boss.locator(".ts-request", has_text=question)
    asked.get_by_role("link", name=re.compile("^Répondre")).click()
    expect(boss.get_by_role("heading", name=f"Répondre à {COLLEAGUE}")).to_be_visible()
    _screen(boss)
    answer = f"{WIDE} {_token()}"
    boss.get_by_label(_label("Réponse (facultatif)")).fill(answer)
    boss.get_by_role("button", name="Envoyer la réponse").click()
    _message(boss, f"Réponse envoyée à {COLLEAGUE}.")

    # Le collègue lit la réponse dans « Mes heures », au bureau comme au téléphone.
    colleague.goto(f"{BASE_URL}/profil/heures/")
    expect(colleague.locator(".ts-requests")).to_contain_text(answer)
    _screen(colleague)
    _no_office_word(colleague)

    # Le bureau note des heures supplémentaires pour l'intervenant, puis les retire.
    pk = _person_pk(boss, TECHNICIAN)
    boss.goto(f"{BASE_URL}/heures/{pk}/?semaine={_monday(today).isoformat()}")
    boss.locator(".ts-overtime").get_by_role("link", name=re.compile("^Noter")).click()
    expect(
        boss.get_by_role("heading", name=f"Heures supplémentaires de {TECHNICIAN}")
    ).to_be_visible()
    _screen(boss)
    note = f"{WIDE} {_token()}"
    boss.get_by_label(_label("Jour")).fill(today.isoformat())
    type_duration(boss, "Durée", "", "15")
    boss.get_by_label(_label("Remarque (facultatif)")).fill(note)
    boss.get_by_role("button", name="Noter les heures").click()
    _message(boss, f"Heures supplémentaires notées : 15 min le {today:%d.%m.%Y}.")
    expect(boss.locator(".ts-overtime-list > li", has_text=note)).to_be_visible()
    expect(boss.get_by_role("heading", name="Demandes de correction")).to_be_visible()
    _screen(boss)
    entry = boss.locator(".ts-overtime-list > li", has_text=note)
    entry.locator("summary").click()
    entry.get_by_role("button", name=re.compile("^Confirmer le retrait")).click()
    _message(boss, "Heures supplémentaires retirées.")

    # Sa fiche d'employé : la carte « Heures – <mois> » (s1-14), puis ses jours de travail.
    boss.goto(f"{BASE_URL}/employes/{pk}/")
    expect(boss.get_by_role("heading", name=re.compile("^Heures – "))).to_be_visible()
    _screen(boss)
    boss.get_by_role("link", name="Jours de travail", exact=True).click()
    expect(boss.get_by_role("heading", name="Jours de travail", exact=True)).to_be_visible()
    _screen(boss)

    # Une intervention de l'intervenant : durée comptée, heures facturables et dépassement.
    number = _new_request(boss, _token())
    _plan(boss, number, slot="Matin", check=[TECHNICIAN], day=today.isoformat())
    boss.goto(f"{BASE_URL}/interventions/{number}/")
    # Aucune heure encore : la carte vide dit « Ajouter » (décision 29).
    boss.get_by_role("link", name="Ajouter des heures", exact=True).click()
    expect(boss.get_by_role("heading", name="Corriger les heures", exact=True)).to_be_visible()
    type_duration(boss, "Durée comptée", "0", "30")
    boss.get_by_role("button", name="Enregistrer la durée comptée").click()
    _message(boss, "Durée comptée enregistrée : 30 min.")
    boss.get_by_label(TECHNICIAN, exact=True).check()
    boss.get_by_label(_label("Jour")).fill(today.isoformat())
    type_duration(boss, "Ou une durée", "", "45")
    boss.get_by_role("button", name="Ajouter les heures").click()
    _message(boss, "Heures ajoutées.")
    _screen(boss)
    boss.goto(f"{BASE_URL}/interventions/{number}/")
    billable = boss.locator("dl.ts-billable")
    expect(billable.locator("div", has_text="Durée comptée")).to_contain_text("30 min")
    # Mots de la relecture du bureau (G17, D-443).
    to_bill = billable.locator("div", has_text="Durée à facturer")
    expect(to_bill).to_contain_text("30 min")
    expect(to_bill).to_contain_text("15 min de plus que prévu")
    _screen(boss)
