"""Aperçu du rythme pendant la saisie (FR-002, T015, revue technique R15)."""

import datetime
import re
from html import unescape

import pytest
from django.urls import reverse

from apps.maintenance import forms
from tests import factories, pages

pytestmark = pytest.mark.django_db

FIVE = {"every": "6", "unit": "month", "next_due": "2027-08-31", "ends_on": "", "lead_days": "30"}


def _preview(office, **changes) -> str:
    response = office.get(reverse("maintenance:preview"), {**FIVE, **changes})
    return pages.as_read(response.content.decode())


def test_the_preview_shows_the_rhythm_and_three_dates(login_client, bureau, today):
    page = _preview(login_client(bureau))
    assert "Tous les 6 mois" in page
    assert "Échéance le <strong>31.08.2027</strong> · demande prévue le 01.08.2027" in page
    # 29 février 2028 (bissextile), puis de nouveau le 31 : aucun glissement.
    assert "29.02.2028" in page and "31.08.2028" in page


# Regression: ISSUE-001 — jour de création déjà arrivé affiché « demande prévue le » (date passée)
# Found by /qa on 2026-12-19
# Report: .local/qa-f14/run-20261219T084209Z/qa-report-localhost-8799-2026-12-19.md
def test_a_creation_day_already_come_says_tomorrow_morning(login_client, bureau, today):
    """Jour de création passé ou du jour : la demande vient au passage suivant du serveur
    (spec, cas limites), jamais « prévue » à une date déjà passée."""
    office = login_client(bureau)
    past = _preview(office, next_due="2027-07-20")
    assert "Échéance le <strong>20.07.2027</strong> · demande au plus tard demain matin" in past
    assert "prévue le 20.06.2027" not in past
    # L'échéance suivante garde son jour : 20.01.2028 moins 30 jours.
    assert "Échéance le <strong>20.01.2028</strong> · demande prévue le 21.12.2027" in past
    this_day = _preview(office, next_due="2027-07-31")
    assert "Échéance le <strong>31.07.2027</strong> · demande au plus tard demain matin" in this_day
    tomorrow = _preview(office, next_due="2027-08-01")
    assert "Échéance le <strong>01.08.2027</strong> · demande prévue le 02.07.2027" in tomorrow


def test_a_past_date_is_refused_with_the_words_of_the_form(login_client, bureau, today):
    """R08-7 : l'aperçu ne promet plus une demande que l'enregistrement refuse ; il dit quoi
    mettre pour une visite en retard."""
    office = login_client(bureau)
    page = _preview(office, next_due="2027-06-30")
    assert forms.PAST_DUE in unescape(page) and "Tous les 6 mois" in page
    assert "demande" not in page and "<ol" not in page
    assert forms.PAST_DUE not in unescape(_preview(office, next_due=today.isoformat()))


def test_a_late_rule_left_unchanged_is_not_refused(login_client, bureau, today):
    """« Modifier » un entretien dont la demande est en retard : sa date, passée, reste la sienne
    tant que le rythme ne change pas, dans l'aperçu comme à l'enregistrement."""
    rule = factories.maintenance_rule(
        bureau, first_due=datetime.date(2027, 6, 30), counts_from=datetime.date(2027, 6, 1)
    )
    page = _preview(login_client(bureau), next_due="2027-06-30", entretien=str(rule.pk))
    assert "Échéance le <strong>30.06.2027</strong>" in page
    assert forms.PAST_DUE not in unescape(page)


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
