"""Façons d'écrire, à un seul endroit du code (lot L1) : téléphones (D-378), montants (D-391)."""

from datetime import date
from decimal import Decimal

import pytest
from django.template import Context, Template
from django.urls import reverse

from apps.core.templatetags.texts import (
    chf,
    chf_text,
    de,
    long_date,
    mail_link,
    period_text,
    phone_link,
    tel_href,
    unbroken,
)
from tests import factories

FORMAT_DETECTION = '<meta name="format-detection" content="telephone=no">'


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("8 h", "8~h"),
        ("1 h 30, par Bea Bureau : 5 m de tube", "1~h~30, par Bea Bureau~: 5 m de tube"),
        ("Au-delà de 16 h : 45 min", "Au-delà de 16~h~: 45~min"),
        ("Fermé « fin d'année » ?", "Fermé «~fin d'année~»~?"),
        ("3 hommes, 2 minutes, 12 30", "3 hommes, 2 minutes, 12 30"),
        (None, ""),
    ],
)
def test_a_duration_is_never_cut_at_the_end_of_a_line(text, shown):
    """D-425 : « 1 h 30 » et « : » restent d'un bloc ; le reste passe à la ligne comme avant."""
    assert unbroken(text) == shown.replace("~", "\u00a0")


def test_the_unbroken_text_is_still_escaped():
    page = Template("{% load texts %}{{ note|unbroken }}").render(Context({"note": "<b> 1 h"}))
    assert page == "&lt;b&gt; 1\u00a0h"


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
def test_an_email_is_a_link_that_only_breaks_before_the_at_sign():
    """D-420 : dans une colonne étroite, « tom.terrain » puis « @exemple.test », jamais au milieu
    d'un mot ; l'adresse envoyée au logiciel de courrier reste entière."""
    assert mail_link(" tom+pro@exemple.test ") == (
        '<a href="mailto:tom%2Bpro@exemple.test">tom+pro<wbr>@exemple.test</a>'
    )
    assert mail_link("") == mail_link(None) == mail_link("sans arobase") == ""
    page = Template("{% load texts %}{{ address|mail_link }}")
    assert "&lt;b&gt;<wbr>@exemple.test" in page.render(Context({"address": "<b>@exemple.test"}))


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


@pytest.mark.parametrize(
    ("name", "written"),
    [
        ("Tom Terrain", "de Tom Terrain"),
        ("Alix Arve", "d'Alix Arve"),
        ("Émile Eau", "d'Émile Eau"),
        ("Yves Yvon", "d'Yves Yvon"),
        ("Hugo Huppe", "de Hugo Huppe"),
    ],
)
def test_de_is_elided_before_a_vowel(name, written):
    """B-F2 (D-394) : « Heures d'Alix », jamais « Heures de Alix »."""
    assert de(name) == written


def test_an_elided_name_stays_escaped_in_a_page():
    page = Template("{% load texts %}Heures {{ name|de }}").render(Context({"name": "Alix <b>"}))
    assert page == "Heures d&#x27;Alix &lt;b&gt;"


def test_a_date_has_one_long_form_and_a_period_says_from_and_to():
    """A-F11, B-F12 (D-393) : « lundi 21.12.2026 », « du … au … », majuscule en début de ligne."""
    assert long_date(date(2026, 12, 21)) == "lundi 21.12.2026"
    assert period_text(date(2026, 12, 9), date(2026, 12, 11)) == "du 09.12.2026 au 11.12.2026"
    assert period_text(date(2026, 12, 9), date(2026, 12, 9)) == "le 09.12.2026"
    page = Template(
        "{% load texts %}{{ a|long_day|capfirst }} · {{ a|period:b|capfirst }} · "
        "{{ a|period:none }} · [{{ none|long_day }}{{ none|period:b }}]"
    ).render(Context({"a": date(2026, 12, 21), "b": date(2027, 1, 3), "none": None}))
    assert page == "Lundi 21.12.2026 · Du 21.12.2026 au 03.01.2027 · le 21.12.2026 · []"


def test_a_phone_card_writes_a_short_period_where_the_hours_would_be():
    """s1-07 (D-457) : « 16.11 – 24.11 » en haut à droite de la carte, comme « 10:00 – 15:30 »."""
    page = Template(
        "{% load texts %}{{ a|short_period:b|capfirst }} · {{ a|short_period:a|capfirst }} · "
        "{{ a|short_period:none }} · [{{ none|short_period:b }}]"
    ).render(Context({"a": date(2026, 12, 21), "b": date(2027, 1, 3), "none": None}))
    assert page == "21.12 – 03.01 · Lundi 21.12 · lundi 21.12 · []"
