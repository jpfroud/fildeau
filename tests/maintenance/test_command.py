"""Commande du passage quotidien (contracts/routes.md §Commande ; TM-051 ; revue technique R12).

Une ligne ``RESULT`` en nombres seulement ; jour suisse ; date de plus d'un jour dans le futur
refusée ; essai sans écriture ; une erreur de la base ne montre ni objet, ni description, ni lieu,
ni demandeur, dans la sortie, les erreurs ou les journaux.
"""

import datetime
import io
import logging

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.interventions.models import Intervention
from apps.maintenance import generate
from apps.maintenance.models import Occurrence

pytestmark = pytest.mark.django_db

UTC = datetime.UTC
COMMAND = "create_maintenance_requests"
# 01.08.2027 à 07:00 en Suisse (heure d'été) : jour de création de l'échéance du 31.08.2027.
MORNING = datetime.datetime(2027, 8, 1, 5, 0, tzinfo=UTC)


def _at(monkeypatch, moment) -> None:
    monkeypatch.setattr(timezone, "now", lambda: moment)


def _run(*args) -> tuple[str, str]:
    out, err = io.StringIO(), io.StringIO()
    call_command(COMMAND, *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


def test_the_summary_is_numbers_only(rule, monkeypatch):
    _at(monkeypatch, MORNING)
    assert _run() == ("RESULT maintenance created=1 deferred=0 errors=0\n", "")
    assert _run() == ("RESULT maintenance created=0 deferred=0 errors=0\n", "")


def test_the_day_is_the_swiss_day(rule, monkeypatch):
    # 31.07 à 21:30 UTC = 23:30 en Suisse : encore le 31.07, rien n'est dû.
    _at(monkeypatch, datetime.datetime(2027, 7, 31, 21, 30, tzinfo=UTC))
    assert "created=0" in _run()[0]
    # 31.07 à 22:30 UTC = 01.08 à 00:30 en Suisse : la demande est créée.
    _at(monkeypatch, datetime.datetime(2027, 7, 31, 22, 30, tzinfo=UTC))
    assert "created=1" in _run()[0]


def test_a_date_after_tomorrow_is_refused(rule, monkeypatch):
    _at(monkeypatch, MORNING)
    with pytest.raises(CommandError) as refused:
        _run("--date", "2027-08-03")
    assert refused.value.returncode == 2
    assert not Occurrence.objects.exists()
    # Demain est accepté (passage relancé juste avant minuit).
    assert "created=1" in _run("--date", "2027-08-02")[0]


@pytest.mark.parametrize("value", ["31.08.2027", "demain", "2027-02-30"])
def test_a_wrong_date_is_refused(rule, value):
    with pytest.raises(CommandError) as refused:
        _run("--date", value)
    assert refused.value.returncode == 2


def test_dry_run_writes_nothing(rule, monkeypatch):
    _at(monkeypatch, MORNING)
    out, err = _run("--dry-run")
    assert out.splitlines() == [
        "Essai : rien n'est enregistré.",
        f"entretien n° {rule.pk} : échéance 2027-08-31, demande prévue le 2027-08-01",
        "RESULT maintenance created=1 deferred=0 errors=0",
    ]
    assert err == ""
    assert not Occurrence.objects.exists() and not Intervention.objects.exists()


def test_a_database_error_shows_no_content(rule, monkeypatch, caplog):
    """La base refuse la demande (nature inconnue) ; le message de PostgreSQL recopie la ligne
    refusée, objet et description compris : ni la sortie ni les journaux ne le reprennent."""
    original = generate.create_intervention

    def wrong_kind(**fields):
        return original(**{**fields, "kind": "inconnue"})

    monkeypatch.setattr(generate, "create_intervention", wrong_kind)
    _at(monkeypatch, MORNING)
    caplog.set_level(logging.DEBUG)
    out, err = io.StringIO(), io.StringIO()
    with pytest.raises(CommandError) as failed:
        call_command(COMMAND, stdout=out, stderr=err)
    assert failed.value.returncode == 1
    assert out.getvalue() == "RESULT maintenance created=0 deferred=0 errors=1\n"
    shown = out.getvalue() + err.getvalue() + str(failed.value) + caplog.text
    assert "IntegrityError" in caplog.text
    for content in (
        rule.subject,
        rule.description,
        rule.location.place,
        rule.location.building.street,
        rule.requester.name,
    ):
        assert content not in shown
    assert not Intervention.objects.exists()
