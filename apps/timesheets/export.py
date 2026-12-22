"""Export mensuel des heures d'une personne (lot F6, spec 015, US8, FR-033, D-269, research.md R9).

Une ligne par jour du mois, du 1er au dernier, puis « Total du mois », calculé sur les minutes.
Les heures sont des heures décimales : valeurs exactes (minutes ÷ 60), affichées à deux
décimales dans le tableur ; deux décimales et un point dans le CSV. Les jours d'une semaine
validée viennent de son relevé. Le tableur et le CSV sont écrits par ``apps.exports
.spreadsheet``, la seule porte des exports pour les heures (EXPORT_DOORS).
"""

from datetime import date, datetime
from decimal import Decimal

from django.utils import timezone

from apps.exports import spreadsheet
from apps.interventions.appointments import WEEKDAYS

from . import days, rules

COLUMNS = (
    "Date",
    "Jour",
    "Type",
    "Journée de base",
    "Hors des heures",
    "Heures supplémentaires notées",
    "Total",
    "Heures supplémentaires",
    "Au-delà de 16 h",
    "Semaine validée",
    "Personne",
)
WIDTHS = (12, 10, 30, 16, 16, 18, 10, 18, 14, 44, 28)
MONTH_TOTAL = "Total du mois"
EXTENSIONS = {
    "xlsx": spreadsheet.XLSX_TYPE,
    "csv": spreadsheet.CSV_TYPE,
}


def hours(minutes: int) -> Decimal:
    """Heures décimales exactes : 90 minutes donnent 1.5, 20 minutes 0.333…"""
    return Decimal(minutes) / Decimal(60)


def validated_text(count: rules.DayCount) -> str:
    """« Validée le 29.12.2026 par Dana Direction », ou vide."""
    validation = count.validation
    if validation is None:
        return ""
    when = timezone.localtime(validation.validated_at)
    return f"Validée le {when:%d.%m.%Y} par {validation.validated_by.display_name}"


def _figures(count) -> list[Decimal]:
    return [
        hours(count.base),
        hours(count.outside),
        hours(count.overtime),
        hours(count.total),
        hours(count.extra),
        hours(count.surplus),
    ]


def month_rows(person, month: date, *, now: datetime) -> list[list]:
    """Les lignes du mois de ``month`` pour ``person`` : ses jours, puis le total du mois."""
    first, last = days.month_bounds(month)
    sheet = days.read([person], first, last, now=now)
    counted = sheet.span(person.pk, first, last)
    name = person.display_name
    rows = [
        [
            count.day,
            WEEKDAYS[count.day.weekday()],
            count.label,
            *_figures(count),
            validated_text(count),
            name,
        ]
        for count in counted
    ]
    rows.append([MONTH_TOTAL, "", "", *_figures(rules.totals(counted)), "", name])
    return rows


def content(person, month: date, extension: str, *, now: datetime) -> bytes:
    """Les octets du fichier : tableur « Heures AAAA-MM » ou CSV."""
    rows = month_rows(person, month, now=now)
    if extension == "csv":
        return spreadsheet.csv_bytes(COLUMNS, rows)
    return spreadsheet.xlsx_bytes(
        COLUMNS,
        rows,
        sheet_title=f"Heures {month:%Y-%m}",
        title=f"Heures {month:%m.%Y}",
        widths=WIDTHS,
    )


def filename(extension: str, month: date) -> str:
    """« heures-2026-12.xlsx » : le mois, jamais le nom de la personne."""
    return f"heures-{month:%Y-%m}.{extension}"
