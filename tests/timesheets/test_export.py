"""Export mensuel des heures d'une personne (lot F6, spec 015, US8, FR-033, D-269, research.md R9).

Relu avec openpyxl : une ligne par jour avec une vraie date, les heures en nombres exacts
affichés à deux décimales, puis le total du mois calculé sur les minutes ; jours d'une semaine
validée tirés du relevé ; CSV en point-virgule et point décimal ; textes neutralisés ; jamais en
cache ; au journal ; refusé au terrain. Données fictives seulement.
"""

import csv
import io
from datetime import date, datetime, time, timedelta

import pytest
from django.urls import reverse
from openpyxl import load_workbook

from apps.core.models import AuditEntry, WorkingDay
from apps.timesheets import export, overtime, weeks

from .conftest import AFTER_WEEK, WEEK, entered, fictitious_week

pytestmark = pytest.mark.django_db

DECEMBER = "2026-12"


@pytest.fixture
def week_worker(clock, bureau, worker):
    """Tom, entré le lundi de la semaine du critère, avec cette semaine fictive."""
    entered(worker, WEEK)
    fictitious_week(worker, bureau)
    return worker


def _get(client, person, extension="xlsx", month=DECEMBER):
    url = reverse(f"timesheets:month_{extension}", args=[person.pk])
    return client.get(url, {"mois": month} if month is not None else {})


def _workbook(response):
    assert response.status_code == 200, response.status_code
    workbook = load_workbook(io.BytesIO(response.content))
    return workbook, workbook.active


def _values(sheet):
    return [[cell.value for cell in row] for row in sheet.iter_rows()]


def _row(sheet, day: date):
    return next(
        row for row in sheet.iter_rows(min_row=2) if row[0].value == datetime(*day.timetuple()[:3])
    )


def _csv(response):
    assert response.status_code == 200, response.status_code
    return list(
        csv.reader(io.StringIO(response.content.decode("utf-8-sig"), newline=""), delimiter=";")
    )


def test_the_office_exports_a_month_with_real_dates_and_numbers(login_client, bureau, week_worker):
    """US8, scénario 1 : une ligne par jour, vraies dates, heures en nombres, total du mois."""
    workbook, sheet = _workbook(_get(login_client(bureau), week_worker))
    assert workbook.sheetnames == ["Heures 2026-12"]
    values = _values(sheet)
    assert values[0] == list(export.COLUMNS)
    # Le même mot qu'à l'écran pour le même nombre (décision 23, D-425, D-608).
    assert values[0][5:8] == ["Heures supplémentaires notées", "Total", "Heures supplémentaires"]
    assert len(values) == 1 + 31 + 1
    assert [row[0] for row in values[1:32]] == [datetime(2026, 12, day) for day in range(1, 32)]
    assert sheet["A2"].is_date and sheet["A2"].number_format == "DD.MM.YYYY"
    assert values[1][1:3] == ["mardi", "Avant l'entrée"]
    monday = _row(sheet, WEEK)
    assert [cell.value for cell in monday[1:9]] == ["lundi", "Travail", 8, 0, 0, 8, 0, 0]
    assert all(cell.number_format == "0.00" and cell.data_type == "n" for cell in monday[3:9])
    wednesday = [cell.value for cell in _row(sheet, WEEK + timedelta(days=2))]
    assert wednesday[3:9] == [8, 3, 0, 11, 3, 0]  # urgence de nuit en plus
    assert _row(sheet, WEEK + timedelta(days=3))[2].value == "Congé"
    assert _row(sheet, WEEK + timedelta(days=4))[2].value.startswith("Férié")
    assert _row(sheet, AFTER_WEEK.date())[6].value == 0.5  # le 29 à 08:00 : 30 minutes
    total = values[-1]
    assert total[:3] == ["Total du mois", None, None]
    assert total[3:9] == [32.5, 3, 0, 35.5, 3, 0]
    assert {row[10] for row in values[1:]} == {"Tom Terrain"}


def test_the_month_total_is_computed_on_the_minutes(login_client, bureau, week_worker):
    for day in (WEEK, WEEK + timedelta(days=1), WEEK + timedelta(days=7)):
        overtime.add(week_worker, actor=bureau, day=day, minutes=20)
    client = login_client(bureau)
    _, sheet = _workbook(_get(client, week_worker))
    third = _row(sheet, WEEK)[5]
    assert abs(third.value - 1 / 3) < 1e-9 and third.number_format == "0.00"
    assert _values(sheet)[-1][5] == 1
    rows = _csv(_get(client, week_worker, "csv"))
    monday = next(row for row in rows if row[0] == "21.12.2026")
    assert monday[5] == "0.33" and monday[7] == "0.33"  # notées, et heures supplémentaires
    assert rows[-1][0] == "Total du mois" and rows[-1][5] == "1.00"


def test_the_csv_uses_semicolons_a_decimal_point_and_swiss_dates(login_client, bureau, week_worker):
    response = _get(login_client(bureau), week_worker, "csv")
    assert response["Content-Type"] == "text/csv; charset=utf-8"
    assert response.content.startswith(b"\xef\xbb\xbf")
    rows = _csv(response)
    assert rows[0] == list(export.COLUMNS)
    assert len(rows) == 33
    wednesday = next(row for row in rows if row[0] == "23.12.2026")
    assert wednesday[1:9] == [
        "mercredi",
        "Travail",
        "8.00",
        "3.00",
        "0.00",
        "11.00",
        "3.00",
        "0.00",
    ]
    assert rows[-1][3:9] == ["32.50", "3.00", "0.00", "35.50", "3.00", "0.00"]


def test_validated_days_come_from_the_record(login_client, bureau, direction, week_worker):
    """US8, scénario 2 : les jours d'une semaine validée viennent du relevé figé."""
    weeks.validate([week_worker.pk], WEEK, actor=direction, now=AFTER_WEEK)
    WorkingDay.objects.filter(weekday=0).update(afternoon_end=time(18, 30))
    _, sheet = _workbook(_get(login_client(bureau), week_worker))
    monday = [cell.value for cell in _row(sheet, WEEK)]
    assert monday[3] == 8
    assert monday[9] == "Validée le 29.12.2026 par Dana Direction"
    next_monday = [cell.value for cell in _row(sheet, WEEK + timedelta(days=7))]
    assert next_monday[3] == 10 and next_monday[9] is None


def test_names_and_labels_never_become_formulas(clock, login_client, bureau, make_user):
    person = entered(
        make_user("formule", "technicien", first_name="=HYPERLINK(1)", last_name="+Essai")
    )
    _, sheet = _workbook(_get(login_client(bureau), person))
    cells = [row[10] for row in sheet.iter_rows(min_row=2)]
    assert {cell.value for cell in cells} == {"'=HYPERLINK(1) +Essai"}
    assert all(cell.data_type == "s" for cell in cells)
    assert all(cell.data_type != "f" for row in sheet.iter_rows() for cell in row)
    rows = _csv(_get(login_client(bureau), person, "csv"))
    assert {row[10] for row in rows[1:]} == {"'=HYPERLINK(1) +Essai"}


def test_only_the_days_of_the_month_even_across_a_week(login_client, bureau, week_worker):
    """La semaine du 30.11 est à cheval sur deux mois : chaque export ne prend que ses jours."""
    _, november = _workbook(_get(login_client(bureau), week_worker, month="2026-11"))
    days = [row[0] for row in _values(november)[1:-1]]
    assert days[0] == datetime(2026, 11, 1) and days[-1] == datetime(2026, 11, 30)
    assert len(days) == 30


def test_file_names_and_no_cache(login_client, bureau, week_worker):
    client = login_client(bureau)
    for extension in ("xlsx", "csv"):
        response = _get(client, week_worker, extension)
        assert (
            response["Content-Disposition"] == f'attachment; filename="heures-2026-12.{extension}"'
        )
        assert response["Cache-Control"] == "no-store"
        assert response["X-Content-Type-Options"] == "nosniff"
        assert "Terrain" not in response["Content-Disposition"]


def test_each_export_goes_to_the_journal(login_client, bureau, week_worker):
    client = login_client(bureau)
    _get(client, week_worker)
    _get(client, week_worker, "csv")
    entries = AuditEntry.objects.filter(action="export.hours").order_by("pk")
    assert [(e.object_type, e.object_id, e.field, e.new_value) for e in entries] == [
        ("user", str(week_worker.pk), "xlsx", "Tom Terrain, 12.2026"),
        ("user", str(week_worker.pk), "csv", "Tom Terrain, 12.2026"),
    ]
    assert {entry.actor_id for entry in entries} == {bureau.pk}


@pytest.mark.parametrize("month", ["9999-12", "2026-13", "abc", "", None])
def test_a_wrong_month_gives_the_current_month(login_client, bureau, week_worker, month):
    response = _get(login_client(bureau), week_worker, month=month)
    assert response.status_code == 200
    assert response["Content-Disposition"] == 'attachment; filename="heures-2026-12.xlsx"'


def test_the_field_is_refused_and_people_without_hours_are_unknown(
    clock, login_client, bureau, direction, worker, worker_b
):
    """US8, scénario 3 : un technicien reçoit 403, même pour ses propres heures."""
    field = login_client(worker)
    for extension in ("xlsx", "csv"):
        assert _get(field, worker, extension).status_code == 403
        assert _get(field, worker_b, extension).status_code == 403
    assert not AuditEntry.objects.filter(action="export.hours").exists()
    office = login_client(direction)
    assert _get(office, bureau).status_code == 404
    assert _get(office, worker).status_code == 200


def test_the_office_page_offers_both_exports_for_the_month(clock, login_client, bureau, worker):
    page = login_client(bureau).get(
        reverse("timesheets:person", args=[worker.pk]), {"mois": "2026-11"}
    )
    text = page.content.decode()
    assert f"{reverse('timesheets:month_xlsx', args=[worker.pk])}?mois=2026-11" in text
    assert f"{reverse('timesheets:month_csv', args=[worker.pk])}?mois=2026-11" in text
    mine = login_client(worker).get(reverse("timesheets:mine")).content.decode()
    assert "mois.xlsx" not in mine and "mois.csv" not in mine
