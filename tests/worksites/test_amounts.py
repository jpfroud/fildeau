"""Saisie suisse des montants (spec 020, research.md R4, TM-083) : un champ texte lu sur le
serveur, commun aux acomptes, au coût horaire et au montant du devis. Valeurs fictives."""

from decimal import Decimal

import pytest
from django import forms
from django.core.exceptions import ValidationError

from apps.worksites.forms import AmountField


def _field(**kwargs):
    return AmountField(label="Montant (CHF)", **kwargs)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12'500.50", "12500.50"),
        ("12 500,50", "12500.50"),
        ("12’500", "12500"),
        ("12\u00a0500,50", "12500.50"),  # espace insécable
        ("12\u202f500", "12500"),  # espace fine insécable
        ("  3000  ", "3000"),
        ("0.5", "0.5"),
        ("1,5", "1.5"),
        ("48763.20", "48763.20"),
        ("48763", "48763"),
        ("9'999'999'999.99", "9999999999.99"),
    ],
)
def test_accepted_forms(text, expected):
    assert _field().clean(text) == Decimal(expected)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("1.000,50", AmountField.default_error_messages["mixed"]),
        ("1,000.50", AmountField.default_error_messages["mixed"]),
        ("12.345", AmountField.default_error_messages["decimals"]),
        ("0", AmountField.default_error_messages["min_value"]),
        ("0.00", AmountField.default_error_messages["min_value"]),
        ("-5", AmountField.default_error_messages["negative"]),
        ("10000000000", AmountField.default_error_messages["max_value"]),
        ("abc", AmountField.default_error_messages["invalid"]),
        ("12..5", AmountField.default_error_messages["invalid"]),
        ("1'2a", AmountField.default_error_messages["invalid"]),
        ("1e3", AmountField.default_error_messages["invalid"]),
        ("NaN", AmountField.default_error_messages["invalid"]),
        ("5" * 31, AmountField.default_error_messages["invalid"]),
    ],
)
def test_refused_forms_each_with_its_message(text, message):
    with pytest.raises(ValidationError) as refused:
        _field().clean(text)
    assert refused.value.messages == [message]


def test_bounds_and_messages_given_by_each_field():
    quote = _field(
        required=False,
        min_value=Decimal("0"),
        error_messages={"negative": "Le montant du devis ne peut pas être négatif."},
    )
    assert quote.clean("") is None
    assert quote.clean("0") == Decimal("0")
    with pytest.raises(ValidationError) as refused:
        quote.clean("-1")
    assert refused.value.messages == ["Le montant du devis ne peut pas être négatif."]
    rate = _field(max_value=Decimal("999.99"))
    assert rate.clean("999.99") == Decimal("999.99")
    with pytest.raises(ValidationError) as refused:
        rate.clean("1000")
    assert refused.value.messages == [AmountField.default_error_messages["max_value"]]
    with pytest.raises(ValidationError) as refused:
        _field().clean("")
    assert refused.value.messages == [AmountField.default_error_messages["required"]]


def test_text_input_with_decimal_keyboard():
    """Un ``type="number"`` refuserait « 12'500 » dans le navigateur (revue, constat 2.2)."""

    class AmountForm(forms.Form):
        amount = _field()

    html = str(AmountForm()["amount"])
    assert 'type="text"' in html and 'inputmode="decimal"' in html
    assert 'autocomplete="off"' in html and 'type="number"' not in html


def test_saved_amount_shown_again_reads_back():
    class AmountForm(forms.Form):
        amount = _field(required=False, min_value=Decimal("0"))

    form = AmountForm(initial={"amount": Decimal("48763.20")})
    assert 'value="48&#x27;763.20"' in str(form["amount"])  # D-391 : comme à l'écran
    assert AmountForm({"amount": "48763.20"}).is_valid()
    assert AmountForm({"amount": "48'763.20"}).is_valid()  # la valeur réaffichée se relit
