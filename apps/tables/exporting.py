"""Exports des tableaux du bureau (lot F15, research.md R8, D-348, FR-011, FR-012, TM-086).

Les lignes de la page (mêmes colonnes selon le rôle, mêmes filtres, même ordre), toutes les
pages, par les fonctions pures du tableur partagé (``apps.exports.spreadsheet``, sa seule porte) :
chaque texte y est neutralisé, montants, heures et nombres sont de vrais nombres, les dates de
vraies dates. Au-delà de 10 000 lignes, aucun fichier : la page demande de filtrer (D-341).
Le journal note le tableau, le format, les filtres choisis et le nombre de lignes, jamais le
contenu ni le texte d'une recherche.
"""

from datetime import date

from django import forms
from django.http import HttpResponse
from django.utils.http import content_disposition_header

from apps.core.audit import record
from apps.exports import spreadsheet

from . import columns
from .columns import Column

FORMATS = {
    "xlsx": (spreadsheet.xlsx_bytes, spreadsheet.XLSX_TYPE),
    "csv": (spreadsheet.csv_bytes, spreadsheet.CSV_TYPE),
}
LIMIT = 10_000
TOO_MANY = (
    "Ce tableau compte plus de 10 000 lignes : choisissez des filtres pour en exporter moins. "
    "Aucun fichier n'a été produit."
)
# Largeur des colonnes du tableur selon leur sorte, en caractères.
WIDTHS = {
    "text": 28,
    "link": 16,
    "money": 14,
    "profit": 14,
    "minutes": 12,
    "date": 12,
    "days": 10,
    "int": 10,
}


def widths(shown: tuple[Column, ...]) -> list[int]:
    return [WIDTHS[column.kind] for column in shown]


def content(listing, reading, extension: str) -> bytes:
    """Octets du fichier : titres des colonnes du rôle, puis les lignes (et le total)."""
    build, _ = FORMATS[extension]
    labels = [column.export_label or column.label for column in reading.columns]
    rows = columns.file_rows(reading.rows, reading.columns)
    if listing.total is not None and reading.rows:
        rows.extend(columns.file_rows([listing.total(reading.rows)], reading.columns))
    if extension == "xlsx":
        title = listing.table.title
        sheet = listing.period(reading.filters)[1] if listing.period is not None else title
        return build(
            labels, rows, sheet_title=sheet[:31], title=title, widths=widths(reading.columns)
        )
    return build(labels, rows)


def filename(listing, extension: str, day: date, filters: dict | None = None) -> str:
    """« chantiers-AAAA-MM-JJ.xlsx » : le tableau et le jour, jamais un filtre ni un nom. Un
    tableau d'une période la nomme à la place du jour : « heures-2026-12-equipe.xlsx » (R44-11,
    D-654) ; un mois n'est pas une donnée personnelle."""
    if listing.period is not None and filters is not None:
        return f"{listing.table.slug}-{listing.period(filters)[0]}.{extension}"
    return f"{listing.table.slug}-{day:%Y-%m-%d}.{extension}"


def download(data: bytes, extension: str, name: str) -> HttpResponse:
    """Pièce jointe jamais gardée en cache ; le nom ne porte aucune donnée personnelle."""
    response = HttpResponse(data, content_type=FORMATS[extension][1])
    response["Content-Disposition"] = content_disposition_header(as_attachment=True, filename=name)
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def chosen_filters(listing, filters: dict) -> str:
    """Filtres choisis, en mots : « État : Annulés, En retard, Recherche » ; le texte d'une
    recherche n'est jamais noté (il peut contenir un nom)."""
    form = listing.form()
    chosen = []
    for name, field in form.fields.items():
        value = filters.get(name)
        default = field.initial if field.initial is not None else ""
        if value in ("", None, False) or value == default:
            continue
        if name == "q":
            chosen.append("Recherche")
        elif isinstance(field, forms.ChoiceField):
            labels = {str(key): text for key, text in field.choices}
            chosen.append(f"{field.label} : {labels.get(str(value), value)}")
        else:
            chosen.append(str(field.label))
    return ", ".join(chosen) or "aucun"


def journal(listing, reading, extension: str, actor) -> None:
    count = len(reading.rows)
    record(
        "export.table",
        actor=actor,
        object_type="export",
        object_id=listing.table.slug,
        field=extension,
        new_value=(
            f"{count} ligne{'s' if count > 1 else ''} ; filtres : "
            f"{chosen_filters(listing, reading.filters)}"
        ),
    )
