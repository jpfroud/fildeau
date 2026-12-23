"""Le bureau exporte la liste « À facturer » du mois et le rapport PDF (US6, T163).

Même serveur et mêmes comptes fictifs que tests/e2e/test_planning.py. Suite du parcours de L4 :
le technicien termine au téléphone une intervention avec une photo, puis le bureau filtre la
vue de suivi sur « Terminée » et sur le mois, exporte le tableur et le CSV, les compare à
l'écran (toutes les pages), puis produit et lit le rapport PDF. Le technicien n'exporte rien.
"""

import csv
import io
import math
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from openpyxl import load_workbook
from playwright.sync_api import Page, expect
from pypdf import PdfReader

from apps.exports.spreadsheet import neutralize
from tests import files
from tests.e2e.shell import type_duration
from tests.e2e.test_billing import _checked, _detail, _interventions, _row, _tile, _token
from tests.e2e.test_field import DESKTOP, PHONE, TECHNICIAN, _finish, _menu, _message, _open
from tests.e2e.test_planning import (
    BASE_URL,
    VIEWPORTS,
    _accessible,
    _label,
    _login,
    _logout,
    _new_request,
    _no_horizontal_scroll,
    _plan,
    _today,
)

pytestmark = pytest.mark.e2e

COLUMNS = [
    "Numéro",
    "Date",
    "Objet",
    "Demandeur",
    "Adresse et lieu",
    "État",
    "Référence de facture",
]
COUNT = re.compile(r"(\d+) intervention")
# Cellules telles qu'affichées : sans le badge « Urgent », ni l'état d'une urgence ouverte, ni
# les mentions grises (« Rendez-vous » ou « Réception » sous la date, N-G11), un saut de ligne
# pour chaque <br>. La carte d'une rangée (téléphone et tablette, R-131) redit les colonnes :
# elle n'en est pas une.
ROWS_SCRIPT = """() => [...document.querySelectorAll("tbody tr")].map((row) =>
  [...row.querySelectorAll("td:not(.iv-cell)")].map((cell) => {
    const copy = cell.cloneNode(true);
    copy.querySelectorAll(".badge, .urg-state, .hint").forEach((extra) => extra.remove());
    copy.querySelectorAll("br").forEach((br) => br.replaceWith("\\n"));
    return copy.textContent.replace(/\\u00a0/g, " ").trim();  // espaces insécables (D-826)
  }))"""


def _month() -> tuple[str, str]:
    """Premier et dernier jour du mois en cours, à Zurich (format des champs de date)."""
    today = datetime.now(ZoneInfo("Europe/Zurich")).date()
    first = today.replace(day=1)
    last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return first.isoformat(), last.isoformat()


def _screen(page: Page) -> list[list[str]]:
    """Toutes les lignes de la vue de suivi filtrée, page après page."""
    count = int(COUNT.search(page.get_by_role("status").inner_text()).group(1))
    filtered = page.url
    rows = []
    for number in range(1, max(1, math.ceil(count / 50)) + 1):
        page.goto(f"{filtered}&page={number}")
        rows.extend(page.evaluate(ROWS_SCRIPT))
    page.goto(filtered)
    assert len(rows) == count
    return rows


def _exports(page: Page) -> None:
    """Ouvre « Exporter », replié sous la liste du Suivi (N-G11, décision 23)."""
    exports = page.locator("details.list-exports")
    if exports.count() and exports.get_attribute("open") is None:
        exports.locator("summary").click()


def _download(page: Page, name: str, folder) -> tuple[str, bytes]:
    _exports(page)
    with page.expect_download() as started:
        page.get_by_role("link", name=name, exact=True).click()
    download = started.value
    target = folder / download.suggested_filename
    download.save_as(target)
    return download.suggested_filename, target.read_bytes()


def _xlsx(content: bytes) -> list[list[str]]:
    def shown(value):
        if isinstance(value, datetime):
            return f"{value:%d.%m.%Y}"
        return "" if value is None else value

    sheet = load_workbook(io.BytesIO(content)).active
    return [[shown(cell.value) for cell in row] for row in sheet.iter_rows()]


def _csv(content: bytes) -> list[list[str]]:
    assert content.startswith(b"\xef\xbb\xbf")
    return list(csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), delimiter=";"))


def test_the_month_to_invoice_and_the_report_are_exported(new_context, tmp_path):
    token = _token()
    photo = tmp_path / f"fuite-{token}.jpg"
    photo.write_bytes(files.image_bytes("JPEG", (1600, 1200)))
    report = f"Joint {token} changé, plus de fuite."
    office = new_context(viewport=DESKTOP, accept_downloads=True).new_page()
    phone = new_context(viewport=PHONE, accept_downloads=True).new_page()

    # Le bureau planifie une demande pour aujourd'hui.
    _login(office, "bureau.demo")
    number = _new_request(office, token)
    _plan(office, number, slot="Matin", check=[TECHNICIAN], day=_today())

    # Au téléphone : une durée, du matériel, une photo, le compte rendu, puis « Terminée ».
    _login(phone, "technicien.demo")
    _open(phone, number)
    phone.get_by_role("link", name="Saisir des heures", exact=True).click()
    type_duration(phone, "Ou une durée", "1", "30")
    phone.get_by_role("button", name="Enregistrer les heures").click()
    _message(phone, "Heures enregistrées : 1 h 30 pour vous seulement.")  # pour qui (R14-3)
    _menu(phone, "Matériel", "Matériel")
    phone.get_by_label(_label("Quantité")).fill("2")
    phone.get_by_label(_label("Article")).fill(f"Joint {token}")
    phone.get_by_role("button", name="Ajouter le matériel").click()
    _message(phone, "Matériel ajouté.")
    _menu(phone, "Photos", "Photos")
    phone.get_by_label(_label("Choisir des photos")).set_input_files(photo)
    phone.get_by_role("button", name="Envoyer les photos").click()
    _message(phone, "Photo ajoutée.")
    _menu(phone, "Compte rendu", "Compte rendu")
    phone.get_by_label(_label("Compte rendu")).fill(report)
    phone.get_by_role("button", name="Enregistrer le compte rendu").click()
    _message(phone, "Compte rendu enregistré.")
    _menu(phone, "Rapport d'intervention", "Rapport d'intervention")
    _finish(phone)

    # Le bureau la voit « À facturer », puis filtre la vue de suivi sur « Terminée » et le mois.
    _tile(office, "À facturer")
    expect(_row(office, number)).to_contain_text("1 h 30")
    _interventions(office)
    first, last = _month()
    office.get_by_label(_label("État")).select_option("terminee")
    office.get_by_label(_label("Du")).fill(first)
    office.get_by_label(_label("Au")).fill(last)
    # Le choix agit seul (D-399) : la liste suit le dernier champ rempli.
    expect(office).to_have_url(re.compile(f"au={last}"))
    expect(office.locator("tbody")).to_contain_text(number)
    _accessible(office)
    screen = _screen(office)
    assert [row[-1] for row in screen if row[0] == number] == [TECHNICIAN]

    # Le tableur et le CSV contiennent exactement la liste affichée (CA-8) : mêmes lignes, même
    # ordre, mêmes valeurs. La dernière colonne de l'écran dit l'intervenant ; celle des fichiers
    # garde la référence de facture (N-G11, D-053), vide pour celle-ci, qui n'est pas facturée.
    shown = [[neutralize(value) for value in row[:-1]] for row in screen]
    day = datetime.now(ZoneInfo("Europe/Zurich")).date().isoformat()
    name, content = _download(office, "Exporter vers Excel", tmp_path)
    assert name == f"suivi-{day}.xlsx"
    xlsx = _xlsx(content)
    name, content = _download(office, "Exporter en CSV", tmp_path)
    assert name == f"suivi-{day}.csv"
    for rows in (xlsx, _csv(content)):
        assert rows[0] == COLUMNS
        assert [row[:-1] for row in rows[1:]] == shown
        assert [row[-1] for row in rows[1:] if row[0] == number] == [""]

    # Le rapport PDF de l'intervention, avec sa photo, est produit puis lu.
    _detail(office, number)
    name, content = _download(office, "Rapport PDF", tmp_path)
    assert name == f"rapport-{number}.pdf"
    reader = PdfReader(io.BytesIO(content))
    text = "\n".join(page.extract_text() for page in reader.pages)
    for expected_text in (
        f"Rapport d'intervention {number}",
        f"Régie Planning {token}",
        f"Robinet {token} qui fuit.",
        TECHNICIAN,
        "1 h 30",
        f"Joint {token}",
        report,
        "Photo 1 · ajoutée le",
    ):
        assert expected_text in text, expected_text
    assert sum(len(page.images) for page in reader.pages) >= 1
    _logout(office)

    # Le technicien n'exporte rien, même par l'adresse directe (US6-3, FR-005).
    for path in (
        "/exports/liste.xlsx",
        "/exports/liste.csv",
        f"/interventions/{number}/rapport.pdf",
    ):
        assert phone.goto(f"{BASE_URL}{path}").status == 403, path
    phone.goto(f"{BASE_URL}/")
    _logout(phone)


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_the_export_buttons_at_both_sizes(page: Page, screen: str, tmp_path):
    """Boutons d'export et « Rapport PDF » : lisibles, accessibles, et ils téléchargent."""
    token = _token()
    _login(page, "bureau.demo")
    number = _new_request(page, token)

    page.goto(f"{BASE_URL}/suivi/?q={number}")
    _checked(page, "Suivi")
    # Un seul « Exporter », replié sous la liste (N-G11) ; ses deux choix s'ouvrent dessous.
    expect(page.get_by_role("link", name="Exporter vers Excel", exact=True)).to_be_hidden()
    _exports(page)
    for name in ("Exporter vers Excel", "Exporter en CSV"):
        expect(page.get_by_role("link", name=name, exact=True)).to_be_visible()
    _, content = _download(page, "Exporter en CSV", tmp_path)
    # Recette R22-10 (D-822) : « Préparation du fichier… » jusqu'au fichier, sans deuxième envoi,
    # puis le bouton revient avec son nom.
    link = page.locator('a[data-export][href*="/exports/liste.csv"]')
    expect(link).not_to_have_attribute("aria-disabled", "true")  # le fichier d'avant est arrivé
    with page.expect_download():
        second = link.evaluate(
            """link => {
              window.seen = [];
              new MutationObserver(() => window.seen.push(link.textContent))
                .observe(link, {childList: true});
              link.click();
              return link.dispatchEvent(new MouseEvent("click", {bubbles: true, cancelable: true}));
            }"""
        )
    assert second is False  # le deuxième toucher ne part pas
    expect(link).to_have_text("Exporter en CSV")
    expect(link).not_to_have_attribute("aria-disabled", "true")
    assert page.evaluate("window.seen") == ["Préparation du fichier…", "Exporter en CSV"]
    assert [row[0] for row in _csv(content)] == ["Numéro", number]

    _detail(page, number)
    expect(page.get_by_role("link", name="Rapport PDF", exact=True)).to_be_visible()
    assert _no_horizontal_scroll(page)
    _accessible(page)
    _, content = _download(page, "Rapport PDF", tmp_path)
    assert content.startswith(b"%PDF-")

    # Session terminée entre-temps : le bouton mène à la connexion, jamais à un fichier HTML.
    page.goto(f"{BASE_URL}/suivi/?q={number}")
    page.context.clear_cookies()
    _exports(page)
    page.get_by_role("link", name="Exporter en CSV", exact=True).click()
    expect(page).to_have_url(re.compile(r"/connexion/\?next=/exports/liste\.csv"))
    expect(page.get_by_role("button", name="Se connecter")).to_be_visible()
