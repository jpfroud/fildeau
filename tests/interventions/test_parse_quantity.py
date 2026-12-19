"""Lecture d'une quantité saisie, extraite de la ligne de matériel (spec 017, revue R6) : même
règle pour la V1 et pour les formulaires du dépôt, chacun gardant sa règle de signe."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from apps.interventions.forms_field import MaterialFields, parse_quantity


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1,5", "1.5"),
        ("1.5", "1.5"),
        ("1'000", "1000"),
        ("1 000", "1000"),
        (" 2 ", "2"),
        ("0,01", "0.01"),
        ("9999999.99", "9999999.99"),
    ],
)
def test_the_written_forms_people_use_are_read(text, value):
    assert parse_quantity(text) == Decimal(value)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "Quantité : un nombre, par exemple 2 ou 1,5."),
        ("deux", "Quantité : un nombre, par exemple 2 ou 1,5."),
        ("1,2,3", "Quantité : un nombre, par exemple 2 ou 1,5."),
        ("NaN", "Quantité : un nombre, par exemple 2 ou 1,5."),
        ("Infinity", "Quantité : un nombre, par exemple 2 ou 1,5."),
        ("0", "La quantité doit être plus grande que 0."),
        ("-1", "La quantité doit être plus grande que 0."),
        ("10000000", "Cette quantité est trop grande."),
        ("9999999.991", "Cette quantité est trop grande."),
        ("1,234", "Quantité : deux décimales au plus."),
    ],
)
def test_a_quantity_must_be_a_positive_number_with_two_decimals(text, message):
    with pytest.raises(ValidationError) as caught:
        parse_quantity(text)
    assert caught.value.messages == [message]


@pytest.mark.parametrize(("text", "value"), [("0", "0"), ("-0", "0"), ("0,5", "0.5")])
def test_zero_is_allowed_when_asked(text, value):
    found = parse_quantity(text, allow_zero=True)
    assert found == Decimal(value) and not found.is_signed()


def test_never_negative_even_when_zero_is_allowed():
    with pytest.raises(ValidationError) as caught:
        parse_quantity("-0,5", allow_zero=True)
    assert caught.value.messages == ["La quantité doit être 0 ou plus."]


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("1,5", None),
        ("0", "La quantité doit être plus grande que 0."),
        ("x", "Quantité : un nombre, par exemple 2 ou 1,5."),
    ],
)
def test_the_material_line_reads_its_quantity_as_before(text, error):
    form = MaterialFields(data={"quantity": text, "unit": "pce", "label": "Joint d'essai"})
    assert form.is_valid() is (error is None)
    if error:
        assert form.errors["quantity"] == [error]
    else:
        assert form.cleaned_data["quantity"] == Decimal("1.5")
