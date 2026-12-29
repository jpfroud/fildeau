"""Données fictives des employés (T022) et contraintes de la base (data-model.md)."""

import io
from datetime import date
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.interventions import absences
from apps.staff import purge
from apps.staff.models import (
    Employee,
    EmployeeDocument,
    LeaveEntitlement,
    LeaveRequest,
    StaffSettings,
)

pytestmark = pytest.mark.django_db


def _run(*args) -> str:
    out = io.StringIO()
    call_command(*args, stdout=out, stderr=io.StringIO())
    return out.getvalue()


def test_seed_is_refused_on_real_data(monkeypatch, make_user):
    monkeypatch.setenv("FILDEAU_DATA_PROTECTED", "1")
    make_user("direction.demo", "direction")
    with pytest.raises(CommandError, match="Refusé"):
        call_command("seed_demo_staff")
    assert Employee.objects.get().job_title == ""


def test_seed_needs_the_demo_accounts(monkeypatch):
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    with pytest.raises(CommandError, match="seed_demo"):
        call_command("seed_demo_staff")


def test_seed_completes_the_demo_cards_once(monkeypatch):
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    monkeypatch.setenv("FILDEAU_DEMO_PASSWORD", "Demo-Fictif-2026!")
    _run("seed_demo")
    assert "Employés fictifs prêts" in _run("seed_demo_staff")
    _run("seed_demo_staff")
    cards = dict(Employee.objects.values_list("user__username", "job_title"))
    assert cards["technicien.demo"] == "Monteur sanitaire"
    assert set(Employee.objects.values_list("work_email", flat=True)) == {
        f"{username}@exemple.test" for username in cards
    }
    assert sorted(EmployeeDocument.objects.values_list("employee__username", "kind")) == [
        ("technicien.demo", "contrat"),
        ("technicien.demo", "formation"),
        ("technicien.demo", "salaire"),
    ]
    assert LeaveEntitlement.objects.filter(year=timezone.localdate().year).count() == 4
    assert sorted(LeaveRequest.objects.values_list("status", flat=True)) == [
        "accepted",
        "pending",
    ]


def test_the_database_refuses_inconsistent_rows(direction, technicien):
    card = Employee.objects.get(user=technicien)
    card.activity_rate = 0
    with transaction.atomic(), pytest.raises(IntegrityError):
        card.save()
    with transaction.atomic(), pytest.raises(IntegrityError):
        StaffSettings.objects.create(pk=2)
    with transaction.atomic(), pytest.raises(IntegrityError):
        LeaveEntitlement.objects.create(
            employee=technicien, year=2026, days=Decimal("20.3"), updated_by=direction
        )
    # Une demande décidée a sa date de décision ; une absence ne suit qu'un congé accepté.
    with transaction.atomic(), pytest.raises(IntegrityError):
        LeaveRequest.objects.create(
            employee=technicien,
            kind="vacances",
            start_date=date(2026, 3, 2),
            end_date=date(2026, 3, 2),
            period="journee",
            status="accepted",
            created_by=technicien,
        )
    with transaction.atomic(), pytest.raises(IntegrityError):
        LeaveRequest.objects.create(
            employee=technicien,
            kind="vacances",
            start_date=date(2026, 3, 3),
            end_date=date(2026, 3, 2),
            period="journee",
            created_by=technicien,
        )


def test_purging_absences_first_keeps_the_leave_until_its_turn(direction, technicien):
    """Revue R14 : l'absence effacée d'abord (autre ordre), le congé reste et perd son lien."""
    added = absences.add_absence(
        worker=technicien,
        start_date=date(2020, 3, 2),
        end_date=date(2020, 3, 2),
        period="journee",
        reason="conge",
        actor=direction,
    )
    item = LeaveRequest.objects.create(
        employee=technicien,
        kind="vacances",
        start_date=date(2020, 3, 2),
        end_date=date(2020, 3, 2),
        period="journee",
        status="accepted",
        created_by=technicien,
        decided_by=direction,
        decided_at=timezone.now(),
        absence=added.absence,
    )
    assert absences.purge_ended_before(date(2024, 1, 1)) == 1
    item.refresh_from_db()
    assert item.absence_id is None
    purge.save_retention(2, actor=direction)
    purge.purge(date(2026, 12, 18))
    assert not LeaveRequest.objects.exists()
