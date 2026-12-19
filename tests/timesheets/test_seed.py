"""Heures fictives (lot F6, T041, research.md R11) : refusées sur des données réelles, jamais en
double ; la semaine du critère, le temps partiel, la semaine validée, la demande en attente et
la durée comptée dépassée sont là."""

import io
from datetime import date, timedelta

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.accounts.models import User
from apps.interventions import planning
from apps.interventions.counted import billable
from apps.interventions.models import Intervention
from apps.staff.models import WorkSchedule
from apps.timesheets import days, rules
from apps.timesheets.models import CorrectionRequest, RequestStatus, WeekValidation

from .conftest import at

pytestmark = pytest.mark.django_db


def _run(*args) -> str:
    out = io.StringIO()
    call_command(*args, stdout=out, stderr=io.StringIO())
    return out.getvalue()


def test_seed_is_refused_on_real_data(monkeypatch, make_user):
    monkeypatch.setenv("FILDEAU_DATA_PROTECTED", "1")
    make_user("direction.demo", "direction")
    with pytest.raises(CommandError, match="Refusé"):
        call_command("seed_demo_hours")
    assert not Intervention.objects.exists()
    assert not WeekValidation.objects.exists()


def test_seed_needs_the_demo_accounts(monkeypatch):
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    with pytest.raises(CommandError, match="seed_demo"):
        call_command("seed_demo_hours")


def test_seed_loads_the_criterion_week_once(monkeypatch, clock):
    """Un mercredi fixe : la semaine d'avant (04.01.2027) n'a aucun jour férié à Genève."""
    clock(at(date(2027, 1, 13), 10))
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    monkeypatch.setenv("FILDEAU_DEMO_PASSWORD", "Demo-Fictif-2026!")
    _run("seed_demo")
    assert "Heures fictives prêtes" in _run("seed_demo_hours")
    assert "déjà chargées" in _run("seed_demo_hours")
    tom = User.objects.get(username="technicien.demo")
    lou = User.objects.get(username="technicien2.demo")
    week = planning.monday_of(timezone.localdate()) - timedelta(days=7)
    assert week == date(2027, 1, 4)
    before = week - timedelta(days=7)
    sheet = days.read([tom], week, week + timedelta(days=6))
    counted = sheet.week(tom.pk, week)
    assert [day.total for day in counted[:5]] == [480, 480, 660, 0, 0]
    assert [day.kind for day in counted[3:5]] == [rules.ABSENCE, rules.CLOSURE]
    assert rules.totals(counted).total == 27 * 60
    assert set(WeekValidation.objects.values_list("worker__username", "monday")) == {
        ("technicien.demo", before),
        ("technicien2.demo", before),
    }
    schedule = WorkSchedule.objects.get(employee=lou)
    assert schedule.thursday_afternoon and not schedule.friday_morning
    assert CorrectionRequest.objects.filter(worker=lou, status=RequestStatus.PENDING).count() == 1
    job = Intervention.objects.get(counted_minutes__isnull=False)
    found = billable(list(job.time_entries.all()), job.counted_minutes)
    assert (job.counted_minutes, found.overrun) == (60, 30)
    assert Intervention.objects.filter(description__contains="fictive").count() == 3
