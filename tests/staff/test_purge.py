"""Conservation des absences et des congés (D-075, D-186, FR-019, FR-020, research.md R6).

Rien n'est effacé tant que la Direction n'a pas choisi de durée ; ensuite, la purge de la nuit
efface ce qui a passé la limite, et le journal ne reçoit que des nombres.
"""

import io
from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions.models import Absence
from apps.staff import purge
from apps.staff.models import LeaveEntitlement, LeaveRequest

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 18)  # limite à deux ans : 18.12.2024


@pytest.fixture
def history(direction, technicien):
    """Absences, demandes et droits fictifs de part et d'autre de la limite."""
    rows = {}
    for name, last_day in (("old", date(2024, 12, 17)), ("kept", date(2024, 12, 18))):
        absence = Absence.objects.create(
            worker=technicien,
            start_date=date(2024, 12, 16),
            end_date=last_day,
            period="journee",
            reason="conge",
            created_by=direction,
        )
        rows[name] = LeaveRequest.objects.create(
            employee=technicien,
            kind="vacances",
            start_date=date(2024, 12, 16),
            end_date=last_day,
            period="journee",
            status="accepted",
            created_by=technicien,
            decided_by=direction,
            decided_at=timezone.now(),
            absence=absence,
        )
    for year in (2023, 2024):
        LeaveEntitlement.objects.create(
            employee=technicien, year=year, days=Decimal("25"), updated_by=direction
        )
    return rows


def test_nothing_is_erased_until_the_direction_chooses(history):
    message = purge.purge(TODAY)
    assert "aucune durée de conservation choisie" in message
    assert LeaveRequest.objects.count() == 2
    assert Absence.objects.count() == 2
    assert LeaveEntitlement.objects.count() == 2
    assert not AuditEntry.objects.filter(action="staff.purge").exists()


def test_only_what_passed_the_limit_is_erased(direction, history):
    assert purge.save_retention(2, actor=direction) is True
    message = purge.purge(TODAY)
    assert message == (
        "Employés : 1 demande(s) de congé, 1 absence(s), 1 droit(s) annuel(s) et 0 photo(s) "
        "effacé(s) (conservation : 2 ans)."
    )
    assert list(LeaveRequest.objects.all()) == [history["kept"]]
    assert list(Absence.objects.all()) == [history["kept"].absence]
    assert list(LeaveEntitlement.objects.values_list("year", flat=True)) == [2024]
    entry = AuditEntry.objects.get(action="staff.purge")
    assert entry.new_value == "limite=2024-12-18 demandes=1 absences=1 droits=1 photos=0"
    # Le lendemain, rien de plus : pas de ligne de journal vide.
    purge.purge(TODAY)
    assert AuditEntry.objects.filter(action="staff.purge").count() == 1


def test_a_planning_absence_without_leave_follows_the_same_limit(direction, technicien):
    Absence.objects.create(
        worker=technicien,
        start_date=date(2020, 3, 2),
        end_date=date(2020, 3, 3),
        period="matin",
        reason="formation",
        created_by=direction,
    )
    purge.save_retention(2, actor=direction)
    purge.purge(TODAY)
    assert not Absence.objects.exists()


def test_the_limit_of_a_leap_day():
    assert purge.limit_for(date(2028, 2, 29), 1) == date(2027, 2, 28)
    assert purge.limit_for(date(2028, 2, 29), 2) == date(2026, 2, 28)
    assert purge.limit_for(date(2026, 12, 18), 5) == date(2021, 12, 18)


def test_only_the_direction_chooses_the_duration(direction, bureau):
    with pytest.raises(PermissionDenied):
        purge.save_retention(2, actor=bureau)
    with pytest.raises(ValueError):
        purge.save_retention(4, actor=direction)
    assert purge.save_retention(None, actor=direction) is False
    purge.save_retention(3, actor=direction)
    entry = AuditEntry.objects.get(action="staff.retention")
    assert (entry.old_value, entry.new_value, entry.actor) == ("", "3", direction)


def test_the_nightly_command_runs_the_staff_purge(history):
    out = io.StringIO()
    call_command("purge_expired", stdout=out)
    assert "Employés : 0 photo(s) de compte désactivé effacée(s)" in out.getvalue()
    assert LeaveRequest.objects.count() == 2
