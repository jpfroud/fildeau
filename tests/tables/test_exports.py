"""Export commun des tableaux (lot F15, research.md R8, D-348, FR-011, FR-012, TM-086).

Les lignes de la page, toutes les pages, dans l'ordre affiché ; les colonnes du rôle ; des
nombres et des dates de tableur ; chaque texte neutralisé ; au-delà de 10 000 lignes, aucun
fichier ; le journal note le tableau, le format, les filtres et le nombre de lignes, jamais le
contenu ni le texte d'une recherche.
"""

import re
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.exports import spreadsheet
from apps.tables import exporting
from tests.tables import make
from tests.tables.trial import PROFIT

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

    params = {"tri": "remaining", "ordre": "desc"}
    page = office.get(reverse("tables:worksites"), params).content.decode()
    shown = re.findall(
        r'<td class="tbl-link tbl-nowrap" data-label="[^"]*">'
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
    assert rows[0].index("Heures du chantier") == rows[0].index("Budget d'heures") + 1
    running = next(row for row in rows if row[1] == sites.running.number)
    assert running[rows[0].index("Heures du chantier")] == 25.5  # 1 530 min en heures décimales
    assert running[rows[0].index("Budget d'heures")] == 40
    assert running[rows[0].index("Travaux à facturer")] == 2
    assert "Rentabilité" not in rows[0]


# Tableau « Heures par mois » (US3) : la ligne de total, à l.écran et dans le fichier --------


def test_the_hours_page_and_file_end_with_the_total(office, technicien, technicien_b, team_hours):
    page = office.get(reverse("tables:hours"), {"mois": "2026-11"}).content.decode()
    assert '<tr class="tbl-total"><td class="tbl-link" data-label="Personne">Total</td>' in page
    assert '<option value="2026-11" selected>Novembre 2026</option>' in page
    data = office.get(reverse("tables:export", args=["heures", "xlsx"]), {"mois": "2026-11"})
    rows = make.sheet_rows(data.content)
    titles = ["Personne", "Heures effectuées", "Heures supplémentaires", "Semaines validées"]
    assert list(rows[0]) == titles
    assert [row[0] for row in rows[1:-1]] == sorted(
        [technicien.display_name, technicien_b.display_name]
    )
    assert list(rows[-1]) == ["Total", 2 * make.FULL_NOVEMBER / 60 + 2, 2, "2 sur 10"]
