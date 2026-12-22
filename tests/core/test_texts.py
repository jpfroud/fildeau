"""Façons d'écrire, à un seul endroit du code (lot L1) : téléphones (D-378), montants (D-391)."""

from decimal import Decimal

import pytest
from django.template import Context, Template
from django.urls import reverse

from apps.core.templatetags.texts import chf, chf_text, phone_link, tel_href
from tests import factories

FORMAT_DETECTION = '<meta name="format-detection" content="telephone=no">'


@pytest.mark.parametrize(
    ("written", "href"),
    [
        ("022 123 45 67", "tel:0221234567"),
        ("+41 (0)22 123 45 67", "tel:+41221234567"),
        ("+41 22 123.45.67", "tel:+41221234567"),
        ("(022) 123-45-67", "tel:0221234567"),
        ("0041 22 123 45 67", "tel:0041221234567"),
        ("", ""),
        (None, ""),
        ("pas de numéro", ""),
    ],
)
def test_a_written_number_becomes_a_tel_address(written, href):
    assert tel_href(written) == href


def test_a_phone_number_is_a_link_shown_as_written():
    assert phone_link("022 123 45 67") == '<a class="tel" href="tel:0221234567">022 123 45 67</a>'
    assert phone_link("") == ""
    page = Template('{% load texts %}{{ number|phone_link|default:"—" }}')
    assert page.render(Context({"number": ""})) == "—"
    assert "&lt;b&gt;" in page.render(Context({"number": "<b>022</b>"}))


@pytest.mark.django_db
def test_the_iphone_no_longer_guesses_phone_numbers(client, login_client, bureau):
    """Sans cette balise, Safari prenait « 2026-0145 » pour un numéro à appeler (A-G1, T-E4)."""
    assert FORMAT_DETECTION in client.get(reverse("accounts:login")).content.decode()
    company = factories.company(bureau, phone="+41 (0)22 000 00 00")
    page = login_client(bureau).get(reverse("directory:company", args=[company.pk]))
    text = page.content.decode()
    assert FORMAT_DETECTION in text
    assert 'Téléphone : <a class="tel" href="tel:+41220000000">+41 (0)22 000 00 00</a>' in text


@pytest.mark.parametrize(
    ("amount", "written"),
    [
        (Decimal("21500"), "CHF 21'500.00"),
        (Decimal("68"), "CHF 68.00"),
        (Decimal("1234567.891"), "CHF 1'234'567.89"),
        (Decimal("0.005"), "CHF 0.01"),
        (Decimal("-1200.5"), "CHF -1'200.50"),
        (0, "CHF 0.00"),
        ("48763.2", "CHF 48'763.20"),
    ],
)
def test_an_amount_is_written_the_swiss_way(amount, written):
    """D-391 (A-F12, B-F12) : « CHF 21'500.00 » partout, jamais « 21 500,00 »."""
    assert chf(amount) == written
    assert chf_text(amount) == written


def test_no_amount_writes_nothing_and_the_apostrophe_is_escaped():
    assert chf(None) == "" and chf("") == "" and chf("abc") == ""
    page = Template('{% load texts %}{{ amount|chf|default:"—" }}')
    assert page.render(Context({"amount": None})) == "—"
    assert page.render(Context({"amount": Decimal("21500")})) == "CHF 21&#x27;500.00"
