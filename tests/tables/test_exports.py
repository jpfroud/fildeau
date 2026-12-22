"""Export commun des tableaux (lot F15, research.md R8, D-348, FR-011, FR-012, TM-086).

Les lignes de la page, toutes les pages, dans l'ordre affiché ; les colonnes du rôle ; des
nombres et des dates de tableur ; chaque texte neutralisé ; au-delà de 10 000 lignes, aucun
fichier ; le journal note le tableau, le format, les filtres et le nombre de lignes, jamais le
contenu ni le texte d'une recherche.
"""

import io
import re
from datetime import date, time, timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from apps.core.models import AuditEntry
from apps.core.templatetags.texts import MONTHS
from apps.exports import spreadsheet
from apps.tables import exporting
from tests import factories
from tests.tables import make
from tests.tables.trial import PROFIT
from tests.timesheets.conftest import hours_entry

pytestmark = pytest.mark.django_db


def _export(client, extension="xlsx", **params):
    return client.get(reverse("tables:export", args=["chantiers", extension]), params)


def test_the_spreadsheet_holds_the_rows_of_the_page_in_its_order(office, trial):
    response = _export(office, tri="amount", ordre="desc", etat="ouvert")
    assert response.status_code == 200
    assert response["Content-Type"] == spreadsheet.XLSX_TYPE
    assert response["Cache-Control"] == "no-store"
    assert 'filename="chantiers-' in response["Content-Disposition"]
    rows = make.sheet_rows(response.content)
    assert rows[0] == ("Numéro", "Client", "Montant")
    assert rows[1:] == [("E-00003", "'@Camille Exemple", 3.5), ("E-00001", "'+Sacha Exemple", 1.5)]


def test_every_formula_start_is_neutralized_in_both_files(office, trial):
    text = make.file_text(make.sheet_rows(_export(office).content))
    csv = make.file_text(make.csv_rows(_export(office, "csv").content))
    for value in ("=1+1 Exemple", "+Sacha Exemple", "-Noé Rivière", "@Camille Exemple"):
        assert f"'{value}" in text
        assert f"'{value}" in csv


def test_the_csv_is_the_shared_excel_csv(office, trial):
    response = _export(office, "csv")
    assert response["Content-Type"] == spreadsheet.CSV_TYPE
    assert response.content.startswith("\ufeff".encode())
    rows = make.csv_rows(response.content)
    assert rows[0] == ["Numéro", "Client", "Montant"]
    assert rows[1] == ["E-00001", "'+Sacha Exemple", "1.50"]


def test_the_no_order_file_keeps_the_titles_decided_with_its_columns(office):
    """D-470 et D-586 : la page dit « Intervention » et « Reçue depuis » ; le fichier garde
    « Date », décidée avec ses colonnes, et dit « Reçue depuis » comme la page."""
    response = office.get(reverse("tables:export", args=["sans-bon", "csv"]))
    titles = make.csv_rows(response.content)[0]
    assert titles[1:3] == ["Date", "Reçue depuis"]
    assert "Intervention" not in titles


def test_the_file_holds_every_page(office, trial):
    trial(120)
    rows = make.sheet_rows(_export(office).content)
    assert len(rows) == 121


def test_an_empty_table_gives_its_titles_only(office, trial):
    trial(0)
    rows = make.sheet_rows(_export(office).content)
    assert rows == [("Numéro", "Client", "Montant")]


def test_more_than_ten_thousand_rows_give_no_file(office, trial, monkeypatch):
    monkeypatch.setattr(exporting, "LIMIT", 2)  # trois lignes contiennent « exemple »
    response = _export(office, etat="", q="exemple")
    assert response.status_code == 302
    assert response.url == f"{reverse('tables:worksites')}?etat=&q=exemple"
    page = office.get(response.url).content.decode()
    assert "plus de 10 000 lignes" in page
    assert not AuditEntry.objects.filter(action="export.table").exists()


def test_the_limit_is_ten_thousand_rows():
    assert exporting.LIMIT == 10_000


def test_an_unknown_table_or_format_is_not_found(office, trial):
    assert office.get(reverse("tables:export", args=["inconnu", "xlsx"])).status_code == 404
    assert office.get(reverse("tables:export", args=["chantiers", "pdf"])).status_code == 404


def test_head_produces_nothing(office, trial):
    """HEAD refusé, comme les exports de L5 (D-152) : aucun fichier ni journal sans contenu."""
    url = reverse("tables:export", args=["chantiers", "csv"])
    response = office.head(url)
    assert response.status_code == 405
    assert response["Allow"] == "GET"
    assert not AuditEntry.objects.filter(action="export.table").exists()
    assert office.get(url).status_code == 200  # GET inchangé


def test_the_journal_notes_the_export_without_its_content(office, bureau, trial):
    _export(office, "csv", etat="ferme", retard="on", q="Sacha Exemple")
    entry = AuditEntry.objects.get(action="export.table")
    assert (entry.actor, entry.object_type, entry.object_id, entry.field) == (
        bureau,
        "export",
        "chantiers",
        "csv",
    )
    assert entry.new_value == "0 ligne ; filtres : État : Fermés, En retard, Recherche"
    for value in (entry.old_value, entry.new_value):
        assert "Sacha" not in value
        assert "E-0000" not in value


def test_office_files_never_hold_the_direction_column(office, boss, trial):
    for extension in ("xlsx", "csv"):
        data = _export(office, extension, tri="profit").content
        rows = make.sheet_rows(data) if extension == "xlsx" else make.csv_rows(data)
        make.assert_no_office_leak(make.file_text(rows), [PROFIT], extension)
    rows = make.sheet_rows(_export(boss).content)
    assert rows[0][-1] == "Rentabilité"
    assert Decimal(str(rows[1][-1])) == PROFIT


# Tableau « Chantiers » (US1, scénario 3, SC-003) ----------------------------------------------


def test_the_worksites_file_follows_the_page_sorted_by_remaining(office, sites):

    params = {"tri": "remaining", "ordre": "desc", "etat": "tous"}
    page = office.get(reverse("tables:worksites"), params).content.decode()
    shown = re.findall(
        r'<td class="tbl-link tbl-nowrap[^"]*" data-label="[^"]*">'
        r'<a href="/chantiers/[^"]+">([^<]+)</a></td><td',
        page,
    )
    rows = make.sheet_rows(_export(office, **params).content)
    # Le nom d'abord (G8), puis le numéro : le fichier suit l'ordre des colonnes de la page.
    assert list(rows[0][:2]) == ["Nom", "Numéro"]
    assert [row[1] for row in rows[1:]] == shown
    assert shown[:3] == [sites.late.number, sites.running.number, sites.finished.number]
    remaining = rows[0].index("Reste à facturer")
    assert [row[remaining] for row in rows[1:4]] == [48763.2, 38763.2, 15000]
    hours, budget = "Heures du chantier (centièmes)", "Budget d'heures (centièmes)"
    assert rows[0].index(hours) == rows[0].index(budget) + 2
    assert rows[0][rows[0].index(hours) + 1] == "Heures du chantier (h:min)"
    running = next(row for row in rows if row[1] == sites.running.number)
    assert running[rows[0].index(hours)] == 25.5  # 1 530 min en heures décimales
    assert running[rows[0].index(hours) + 1] == timedelta(minutes=1530)  # 25:30, en durée
    assert running[rows[0].index(budget)] == 40
    assert running[rows[0].index("Travaux à facturer")] == 2
    assert "Rentabilité" not in rows[0]


# Tableau « Heures par mois » (US3) : la ligne de total, à l.écran et dans le fichier --------


def test_the_hours_page_and_file_end_with_the_total(office, technicien, technicien_b, team_hours):
    page = office.get(reverse("tables:hours"), {"mois": "2026-11"}).content.decode()
    assert '<tr class="tbl-total"><td class="tbl-link" data-label="Personne">Total</td>' in page
    assert '<option value="2026-11" selected>Novembre 2026</option>' in page
    data = office.get(reverse("tables:export", args=["heures", "xlsx"]), {"mois": "2026-11"})
    rows = make.sheet_rows(data.content)
    titles = [
        "Personne",
        "Heures effectuées (centièmes)",
        "Heures effectuées (h:min)",
        "Heures supplémentaires (centièmes)",
        "Heures supplémentaires (h:min)",
        "Semaines validées",
    ]
    assert list(rows[0]) == titles
    assert [row[0] for row in rows[1:-1]] == sorted(
        [technicien.display_name, technicien_b.display_name]
    )
    worked = 2 * make.FULL_NOVEMBER + 120
    total = ["Total", worked / 60, timedelta(minutes=worked), 2, timedelta(hours=2), "2 sur 10"]
    assert list(rows[-1]) == total


def test_exported_hours_say_they_are_hundredths_and_add_up_to_the_total(
    office, bureau, technicien, technicien_b, team_hours
):
    """Recette R55-2 (D-659) : 16 h 07 à l'écran s'écrit 16.12 dans le fichier, sous un titre qui
    dit « centièmes » (D-269 garde les heures décimales, que la paie multiplie), et 16:07 dans
    la colonne « (h:min) » qui la suit, au format durée. Le tableur garde la valeur exacte : la
    somme de la colonne retombe sur la ligne « Total » ; le CSV écrit deux décimales. Recette
    R55-3 : chaque colonne est aussi large que son titre entier ; un nombre sans décimales."""
    job = factories.intervention(bureau)
    hours_entry(job, technicien_b, date(2026, 11, 11), time(20), time(20, 7))
    url = reverse("tables:export", args=["heures", "xlsx"])
    rows = make.sheet_rows(office.get(url, {"mois": "2026-11"}).content)
    worked = rows[0].index("Heures effectuées (centièmes)")
    assert rows[0][worked + 1] == "Heures effectuées (h:min)"
    people = {row[0]: row[worked] for row in rows[1:-1]}
    assert people[technicien_b.display_name] == pytest.approx((make.FULL_NOVEMBER + 7) / 60)
    assert round(sum(people.values()), 2) == round(rows[-1][worked], 2)
    clock = {row[0]: row[worked + 1] for row in rows[1:-1]}
    assert clock[technicien_b.display_name] == timedelta(minutes=make.FULL_NOVEMBER + 7)
    assert sum(clock.values(), timedelta()) == rows[-1][worked + 1]
    book = load_workbook(io.BytesIO(office.get(url, {"mois": "2026-11"}).content))
    try:
        sheet = book.worksheets[0]
        assert sheet.cell(row=2, column=worked + 1).number_format == "0.00"
        assert sheet.cell(row=2, column=worked + 2).number_format == "[h]:mm"
        for index, title in enumerate(rows[0], start=1):
            assert sheet.column_dimensions[get_column_letter(index)].width >= len(title) + 2
    finally:
        book.close()
    csv = make.csv_rows(
        office.get(reverse("tables:export", args=["heures", "csv"]), {"mois": "2026-11"}).content
    )
    written = {row[0]: row[worked] for row in csv[1:-1]}
    assert written[technicien_b.display_name] == f"{(make.FULL_NOVEMBER + 7) / 60:.2f}"
    hours, minutes = divmod(make.FULL_NOVEMBER + 7, 60)
    assert {row[0]: row[worked + 1] for row in csv[1:-1]}[technicien_b.display_name] == (
        f"{hours}:{minutes:02d}"
    )


def test_the_hours_of_a_month_name_their_month_in_the_file_and_on_the_sheet(office, trial):
    """Recette R44-11 (D-654) : « Heures par mois » du mois choisi, exporté plus tard, se nomme
    « heures-AAAA-MM-equipe » et son onglet dit « Heures <mois> » : deux mois exportés le même jour
    ne se confondent plus. Les autres tableaux gardent le jour de l'export."""
    chosen = (timezone.localdate().replace(day=1) - timedelta(days=1)).replace(day=1)
    url = reverse("tables:export", args=["heures", "xlsx"])
    response = office.get(url, {"mois": f"{chosen:%Y-%m}"})
    assert f'filename="heures-{chosen:%Y-%m}-equipe.xlsx"' in response["Content-Disposition"]
    book = load_workbook(io.BytesIO(response.content), read_only=True)
    try:
        assert book.sheetnames == [f"Heures {MONTHS[chosen.month - 1]} {chosen.year}"]
    finally:
        book.close()
    csv = office.get(reverse("tables:export", args=["heures", "csv"]), {"mois": f"{chosen:%Y-%m}"})
    assert f'filename="heures-{chosen:%Y-%m}-equipe.csv"' in csv["Content-Disposition"]
    today = timezone.localdate()
    assert f'filename="chantiers-{today:%Y-%m-%d}.xlsx"' in _export(office)["Content-Disposition"]
