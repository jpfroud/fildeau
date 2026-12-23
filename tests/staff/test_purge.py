"""Conservation des absences, des congés et des documents d'un employé (D-075, D-186, D-423,
FR-019, FR-020, FR-032, research.md R6).

Rien n'est effacé tant que la Direction n'a pas choisi de durée ; ensuite, la purge de la nuit
efface ce qui a passé la limite, et le journal ne reçoit que des nombres.
"""

import io
from datetime import date, datetime
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions.models import Absence
from apps.staff import documents, purge
from apps.staff.models import Employee, EmployeeDocument, LeaveEntitlement, LeaveRequest
from tests import files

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
        "Employés : 1 demande(s) de congé, 1 absence(s), 1 droit(s) annuel(s), 0 document(s) et "
        "0 photo(s) effacé(s) (conservation : 2 ans)."
    )
    assert list(LeaveRequest.objects.all()) == [history["kept"]]
    assert list(Absence.objects.all()) == [history["kept"].absence]
    assert list(LeaveEntitlement.objects.values_list("year", flat=True)) == [2024]
    entry = AuditEntry.objects.get(action="staff.purge")
    assert entry.new_value == (
        "limite=2024-12-18 demandes=1 absences=1 droits=1 documents=0 photos=0"
    )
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


# Documents d'un employé parti (lot L6, FR-032, D-423) -------------------------------------------


@pytest.fixture
def leaver(direction, technicien):
    """Compte désactivé depuis le 01.12.2024, avec un document ajouté avant son départ."""
    document = _document(technicien, direction, date(2023, 5, 4))
    technicien.is_active = False
    technicien.save()
    Employee.objects.filter(user=technicien).update(inactive_since=date(2024, 12, 1))
    return document


def _document(user, actor, day: date) -> EmployeeDocument:
    document = documents.add(user, kind="contrat", uploaded=files.pdf(), actor=actor)
    added = timezone.make_aware(datetime(day.year, day.month, day.day, 9))
    EmployeeDocument.objects.filter(pk=document.pk).update(uploaded_at=added)
    return document


def _purge(callbacks) -> str:
    with callbacks(execute=True):
        return purge.purge(TODAY)


def test_the_documents_of_a_leaver_are_erased_after_the_chosen_years(
    direction, leaver, django_capture_on_commit_callbacks
):
    purge.save_retention(2, actor=direction)
    message = _purge(django_capture_on_commit_callbacks)
    assert "1 document(s)" in message
    assert not EmployeeDocument.objects.exists()
    assert not default_storage.exists(leaver.file.name)
    entry = AuditEntry.objects.get(action="staff.purge")
    assert "documents=1" in entry.new_value
    assert "bon.pdf" not in entry.new_value


def test_without_a_duration_the_documents_stay(leaver, django_capture_on_commit_callbacks):
    message = _purge(django_capture_on_commit_callbacks)
    assert "aucune absence, demande ni document effacé" in message
    assert EmployeeDocument.objects.count() == 1
    assert default_storage.exists(leaver.file.name)


def test_the_documents_of_an_active_employee_are_never_erased_by_the_purge(
    direction, technicien, django_capture_on_commit_callbacks
):
    _document(technicien, direction, date(2010, 1, 4))
    purge.save_retention(2, actor=direction)
    _purge(django_capture_on_commit_callbacks)
    assert EmployeeDocument.objects.count() == 1


def test_a_recent_departure_and_a_late_document_wait(
    direction, leaver, technicien, technicien_b, django_capture_on_commit_callbacks
):
    """La durée se compte depuis le départ, et un document rangé après lui a droit au même temps."""
    late = _document(technicien, direction, date(2025, 2, 3))
    recent = _document(technicien_b, direction, date(2020, 1, 6))
    technicien_b.is_active = False
    technicien_b.save()
    purge.save_retention(2, actor=direction)
    _purge(django_capture_on_commit_callbacks)
    assert set(EmployeeDocument.objects.values_list("pk", flat=True)) == {late.pk, recent.pk}
    # Vu désactivé pour la première fois cette nuit : c'est sa date de départ.
    assert Employee.objects.get(user=technicien_b).inactive_since == TODAY


def test_an_account_closed_long_ago_keeps_its_real_departure(technicien):
    """Fermé avant que la date existe : le lendemain de la désactivation du journal, pas ce soir,
    et la dernière désactivation seulement."""
    technicien.is_active = False
    technicien.save()

    def noted(action, day):
        AuditEntry.objects.create(
            action=action,
            object_type="account",
            object_id=str(technicien.pk),
            at=timezone.make_aware(datetime(2026, 10, day, 23, 30)),
        )

    noted("account.deactivate", 1)
    noted("account.reactivate", 2)
    noted("account.deactivate", 9)
    purge.purge(TODAY)
    assert Employee.objects.get(user=technicien).inactive_since == date(2026, 10, 10)


def test_the_departure_date_is_kept_then_cleared_when_the_account_reopens(technicien):
    card = Employee.objects.filter(user=technicien)
    technicien.is_active = False
    technicien.save()
    purge.purge(TODAY)
    assert card.get().inactive_since == TODAY
    purge.purge(date(2027, 3, 1))
    assert card.get().inactive_since == TODAY
    technicien.is_active = True
    technicien.save()
    purge.purge(date(2027, 3, 2))
    assert card.get().inactive_since is None
