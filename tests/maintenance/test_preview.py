"""Aperçu du rythme pendant la saisie (FR-002, T015, revue technique R15)."""

import re

import pytest
from django.urls import reverse

from tests import factories

pytestmark = pytest.mark.django_db

FIVE = {"every": "6", "unit": "month", "next_due": "2027-08-31", "ends_on": "", "lead_days": "30"}


def test_the_preview_shows_the_rhythm_and_three_dates(login_client, bureau, today):
    page = login_client(bureau).get(reverse("maintenance:preview"), FIVE).content.decode()
    assert "Tous les 6 mois" in page
    assert "Échéance le <strong>31.08.2027</strong> · demande prévue le 01.08.2027" in page
    # 29 février 2028 (bissextile), puis de nouveau le 31 : aucun glissement.
    assert "29.02.2028" in page and "31.08.2028" in page


def test_incomplete_or_wrong_values_give_a_plain_hint(login_client, bureau, today):
    office = login_client(bureau)
    for values in ({}, {**FIVE, "every": "0"}, {**FIVE, "next_due": "demain"}):
        page = office.get(reverse("maintenance:preview"), values).content.decode()
        assert "Indiquez le rythme et la prochaine échéance" in page


def test_an_end_before_the_next_due_is_said(login_client, bureau, today):
    values = {**FIVE, "ends_on": "2027-08-01"}
    page = login_client(bureau).get(reverse("maintenance:preview"), values).content.decode()
    assert "Aucune échéance" in page


def test_the_edit_preview_keeps_the_month_end_series(login_client, bureau, today):
    """Rythme et échéance inchangés : la série de l'entretien, pas une nouvelle depuis le 30."""
    import datetime

    rule = factories.maintenance_rule(
        bureau,
        every=1,
        unit="month",
        first_due=datetime.date(2027, 1, 31),
        counts_from=datetime.date(2027, 9, 1),
    )
    values = {**FIVE, "every": "1", "next_due": "2027-09-30", "entretien": str(rule.pk)}
    page = login_client(bureau).get(reverse("maintenance:preview"), values).content.decode()
    assert "31.10.2027" in page and "30.10.2027" not in page


def test_the_rhythm_group_sends_only_the_five_fields(login_client, bureau, rule, today):
    """Ni objet, ni description, ni jeton dans l'adresse de l'aperçu (R15)."""
    page = (
        login_client(bureau)
        .get(reverse("maintenance:create"), {"lieu": rule.location.pk})
        .content.decode()
    )
    include = re.search(r'hx-include="([^"]+)"', page).group(1)
    assert include == "#id_every, #id_unit, #id_next_due, #id_ends_on, #id_lead_days"
    group = re.search(r"<fieldset[^>]*hx-get=[^>]*>", page).group(0)
    assert "subject" not in group and "description" not in group and "csrf" not in group
