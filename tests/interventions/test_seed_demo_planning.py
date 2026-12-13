"""Planning fictif pour mesurer le mois et le jour en E2E (SC-002 de 002) : jamais sur du réel."""

import io
from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.interventions import planning
from apps.interventions.management.commands import seed_demo_planning
from apps.interventions.models import Intervention, Status

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def small_volume(monkeypatch):
    monkeypatch.setattr(seed_demo_planning, "INTERVENTIONS", 9)
    monkeypatch.setattr(planning, "today", lambda: date(2026, 12, 13))


def _run(*args) -> str:
    out = io.StringIO()
    call_command(*args, stdout=out, stderr=io.StringIO())
    return out.getvalue()


def test_refused_when_protected(monkeypatch, make_user):
    monkeypatch.setenv("FILDEAU_DATA_PROTECTED", "1")
    make_user("bureau.demo", "bureau")
    with pytest.raises(CommandError, match="Refusé"):
        call_command("seed_demo_planning")
    assert not Intervention.objects.exists()
    assert get_user_model().objects.count() == 1


def test_needs_the_demo_accounts(monkeypatch):
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    with pytest.raises(CommandError, match="seed_demo"):
        call_command("seed_demo_planning")


def test_fills_the_current_month_once(monkeypatch):
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    monkeypatch.setenv("FILDEAU_DEMO_PASSWORD", "Demo-Fictif-2026!")
    _run("seed_demo")
    assert "8 intervenants fictifs, 9 rendez-vous en 12.2026" in _run("seed_demo_planning")
    _run("seed_demo_planning")
    workers = get_user_model().objects.filter(username__startswith="volume")
    assert workers.count() == 8
    assert all(w.is_field_worker and not w.has_usable_password() for w in workers)
    items = Intervention.objects.filter(description=seed_demo_planning.DESCRIPTION)
    assert items.count() == 9
    assert set(items.values_list("status", flat=True)) == {Status.PLANIFIEE}
    assert {item.appointment_start_date.month for item in items} == {12}
    assert all(item.assignments.count() == 1 for item in items)
