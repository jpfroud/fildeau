"""Dates plausibles d'une saisie (D-885) : une année tapée sur deux chiffres (« 0026 ») ou à la
limite du calendrier (« 9999 ») est une faute de frappe, jamais une date. Une seule règle, pour les
champs (``validators=[plausible]``) et pour les services."""

from datetime import date

from django.core.exceptions import ValidationError

YEARS = (2000, 2100)
OUT_OF_RANGE = f"Choisissez une date entre {YEARS[0]} et {YEARS[1]}."


def in_range(day: date) -> bool:
    return YEARS[0] <= day.year <= YEARS[1]


def plausible(day: date) -> None:
    if not in_range(day):
        raise ValidationError(OUT_OF_RANGE, code="year")
