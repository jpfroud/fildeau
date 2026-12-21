"""Valeurs d'un fichier importé (US6, research.md R5, D-349) : textes, titres, montants et
quantités à la suisse, nombres entiers, dates ; chaque refus avec sa raison en français."""

from datetime import date, datetime
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from apps.tables.imports import values


def test_texts_and_headings_are_cleaned():
    assert values.text("  Rue   des  Essais \t") == "Rue des Essais"
    assert values.text(None) == "" and values.text(1200.0) == "1200"
    assert values.heading("  Référence  du DEVIS ") == values.heading("reference du devis")
    assert values.heading("NPA") == "npa"


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ("1'250.50", Decimal("1250.50")),
        ("1 250,50", Decimal("1250.50")),
        ("1250.5", Decimal("1250.5")),
        ("1’250", Decimal("1250")),
        (1250.5, Decimal("1250.5")),
        (0, Decimal("0")),
        ("", None),
        (None, None),
    ],
)
def test_swiss_amounts(cell, expected):
    assert values.amount(cell) == expected


@pytest.mark.parametrize(
    ("cell", "reason"),
    [
        ("12,500.50", "sans mêler les deux"),
        ("-5", "ne peut pas être négatif"),
        ("12.505", "Deux décimales au plus"),
        ("douze", "Écrivez un montant en francs"),
    ],
)
def test_refused_amounts_say_why(cell, reason):
    with pytest.raises(ValidationError) as refused:
        values.amount(cell)
    assert reason in refused.value.messages[0]


def test_quantities_and_whole_numbers():
    assert values.quantity("1'000") == Decimal("1000")
    assert values.quantity("1,5") == Decimal("1.5")
    assert values.quantity(0) == Decimal("0") and values.quantity("") is None
    with pytest.raises(ValidationError, match="0 ou plus"):
        values.quantity("-1")
    assert values.whole("40") == 40 and values.whole(40.0) == 40 and values.whole("1'200") == 1200
    assert values.whole(" ") is None
    for cell, reason in (("4,5", "nombre entier"), ("0", "plus grand que 0"), ("abc", "entier")):
        with pytest.raises(ValidationError, match=reason):
            values.whole(cell)


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ("05.12.2026", date(2026, 12, 5)),
        ("5.12.2026", date(2026, 12, 5)),
        ("2026-12-05", date(2026, 12, 5)),
        (datetime(2026, 12, 5, 0, 0), date(2026, 12, 5)),
        (date(2026, 12, 5), date(2026, 12, 5)),
        ("", None),
    ],
)
def test_dates(cell, expected):
    assert values.day(cell) == expected


@pytest.mark.parametrize("cell", ["31.02.2026", "hier", "12/05/2026"])
def test_refused_dates_say_how_to_write_them(cell):
    with pytest.raises(ValidationError, match="05.12.2026"):
        values.day(cell)
