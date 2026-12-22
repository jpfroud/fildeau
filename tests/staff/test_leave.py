"""Demandes de congé et décisions (D-183, FR-007 à FR-012, data-model.md)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions.absences import add_absence, remove_absence
from apps.interventions.models import Absence
from apps.staff import leave, notify
from apps.staff.models import LeaveEntitlement, LeaveRequest
from tests import factories
from tests.locks import race
from tests.staff.conftest import leave_data, next_monday

pytestmark = pytest.mark.django_db


@pytest.fixture
def sent(monkeypatch):
    """Appels au point de notification (D-188), relevés après la validation."""
    calls = []
    monkeypatch.setattr(
        notify, "notify_leave_decision", lambda item, event, actor: calls.append((item.pk, event))
    )
    return calls


def _request(user, start, end=None, **extra):
    return leave.request_leave(leave_data(start, end, **extra), actor=user)


def test_an_employee_asks_for_himself_and_the_request_waits(
    technicien, monday, sent, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        item = _request(technicien, monday, monday + timedelta(days=4), period="journee")
    assert item.status == "pending" and item.employee == technicien
    assert item.decided_at is None and item.absence is None
    assert sent == [(item.pk, "request")]
    entry = AuditEntry.objects.get(action="leave.request")
    assert entry.actor == technicien
    friday = monday + timedelta(days=4)
    assert entry.new_value == (
        f"employee={technicien.pk} vacances {monday:%Y-%m-%d}..{friday:%Y-%m-%d} journee"
    )


def test_the_note_never_reaches_the_journal(technicien, monday):
    data = leave_data(monday) | {"note": "Mariage de ma sœur"}
    item = leave.request_leave(data, actor=technicien)
    assert item.note == "Mariage de ma sœur"
    assert "Mariage" not in " ".join(AuditEntry.objects.values_list("new_value", flat=True))


def test_a_past_first_day_is_refused(technicien):
    yesterday = timezone.localdate() - timedelta(days=1)
    with pytest.raises(ValidationError) as error:
        _request(technicien, yesterday)
    assert error.value.message_dict == {"start_date": [leave.PAST]}
    assert not LeaveRequest.objects.exists()


def test_dates_must_be_ordered_and_bounded(technicien, monday):
    with pytest.raises(ValidationError) as error:
        _request(technicien, monday, monday - timedelta(days=1))
    assert error.value.message_dict == {"end_date": [leave.END_BEFORE_START]}
    with pytest.raises(ValidationError) as error:
        _request(technicien, monday, monday + timedelta(days=leave.MAX_DAYS))
    assert error.value.message_dict == {"end_date": [leave.TOO_LONG]}


def test_two_requests_of_one_employee_never_overlap(technicien, technicien_b, direction, monday):
    first = _request(technicien, monday, monday + timedelta(days=2))
    with pytest.raises(ValidationError) as error:
        _request(technicien, monday + timedelta(days=2), period="matin")
    assert error.value.messages == [
        leave.OVERLAP.format(when=f"du {monday:%d.%m.%Y} au {monday + timedelta(days=2):%d.%m.%Y}")
    ]
    # Un autre employé, ou une demande refusée, ne gêne pas.
    _request(technicien_b, monday)
    leave.refuse(first.pk, actor=direction)
    assert _request(technicien, monday).status == "pending"


def test_accepting_puts_a_leave_absence_in_the_planning(
    direction, technicien, monday, sent, django_capture_on_commit_callbacks
):
    item = _request(technicien, monday, monday + timedelta(days=1))
    with django_capture_on_commit_callbacks(execute=True):
        outcome = leave.accept(item.pk, actor=direction)
    item.refresh_from_db()
    assert item.status == "accepted" and item.decided_by == direction
    absence = item.absence
    assert (absence.worker, absence.start_date, absence.end_date) == (
        technicien,
        monday,
        monday + timedelta(days=1),
    )
    assert absence.reason == "conge" and absence.period == "journee"
    assert outcome.alerts == []
    assert sent == [(item.pk, "accept")]
    assert AuditEntry.objects.filter(action="leave.accept", object_id=str(item.pk)).count() == 1


def test_an_office_employee_leave_stays_out_of_the_planning(direction, bureau, monday):
    item = _request(bureau, monday)
    leave.accept(item.pk, actor=direction)
    item.refresh_from_db()
    assert item.status == "accepted" and item.absence is None
    assert not Absence.objects.exists()


def test_a_decision_is_taken_once(direction, technicien, monday):
    item = _request(technicien, monday)
    leave.accept(item.pk, actor=direction)
    for decide in (leave.accept, leave.refuse):
        with pytest.raises(ValidationError) as error:
            decide(item.pk, actor=direction)
        assert error.value.messages == [leave.ALREADY_DECIDED]
    assert Absence.objects.count() == 1


@pytest.mark.parametrize("role_fixture", ["bureau", "technicien"])
def test_only_the_direction_decides(request, technicien_b, monday, role_fixture):
    actor = request.getfixturevalue(role_fixture)
    item = _request(technicien_b, monday)
    for decide in (leave.accept, leave.refuse, leave.withdraw):
        with pytest.raises(PermissionDenied):
            decide(item.pk, actor=actor)
    with pytest.raises(PermissionDenied):
        leave.add_leave(technicien_b, leave_data(monday), actor=actor)
    with pytest.raises(PermissionDenied):
        leave.save_entitlement(technicien_b, 2026, Decimal("25"), Decimal("0"), actor=actor)
    item.refresh_from_db()
    assert item.status == "pending"


def test_a_refusal_keeps_its_reason_out_of_the_journal(direction, technicien, monday):
    item = _request(technicien, monday)
    leave.refuse(item.pk, actor=direction, note="  Trop de monde en congé  ")
    item.refresh_from_db()
    assert item.status == "refused" and item.decision_note == "Trop de monde en congé"
    assert "monde" not in AuditEntry.objects.get(action="leave.refuse").new_value


def test_an_employee_cancels_only_his_own_waiting_request(
    direction, technicien, technicien_b, monday
):
    item = _request(technicien, monday)
    with pytest.raises(LeaveRequest.DoesNotExist):
        leave.cancel(item.pk, actor=technicien_b)
    assert leave.cancel(item.pk, actor=technicien).status == "cancelled"
    accepted = _request(technicien, monday + timedelta(days=7))
    leave.accept(accepted.pk, actor=direction)
    with pytest.raises(ValidationError) as error:
        leave.cancel(accepted.pk, actor=technicien)
    assert error.value.messages == [leave.ALREADY_DECIDED]


def test_the_planning_refuses_to_remove_a_leave_absence_until_it_is_withdrawn(
    direction, bureau, technicien, monday, sent, django_capture_on_commit_callbacks
):
    outcome = leave.add_leave(technicien, leave_data(monday), actor=direction)
    item = outcome.leave
    assert item.status == "accepted" and item.decided_by == direction
    with pytest.raises(ValidationError) as error:
        remove_absence(item.absence_id, actor=bureau)
    assert error.value.messages == [leave.LINKED]
    with django_capture_on_commit_callbacks(execute=True):
        leave.withdraw(item.pk, actor=direction)
    item.refresh_from_db()
    assert item.status == "withdrawn"
    assert item.absence.is_removed and item.absence.removed_by == direction
    assert sent == [(item.pk, "withdraw")]
    with pytest.raises(ValidationError) as error:
        leave.withdraw(item.pk, actor=direction)
    assert error.value.messages == [leave.NOT_ACCEPTED]


def test_a_planning_refusal_keeps_the_request_waiting(direction, bureau, technicien, monday):
    add_absence(
        worker=technicien,
        start_date=monday,
        end_date=monday,
        period="matin",
        reason="formation",
        actor=bureau,
    )
    item = _request(technicien, monday)
    with pytest.raises(ValidationError):
        leave.accept(item.pk, actor=direction)
    item.refresh_from_db()
    assert item.status == "pending" and item.absence is None
    assert not AuditEntry.objects.filter(action="leave.accept").exists()


def test_a_deactivated_field_worker_leave_cannot_reach_the_planning(direction, technicien, monday):
    item = _request(technicien, monday)
    technicien.is_active = False
    technicien.save()
    with pytest.raises(ValidationError) as error:
        leave.accept(item.pk, actor=direction)
    assert error.value.messages == [leave.INACTIVE]


def test_a_direct_leave_warns_about_planned_work(direction, bureau, technicien, monday):
    planned = factories.planned(bureau, [technicien], monday)
    outcome = leave.add_leave(technicien, leave_data(monday), actor=direction)
    assert len(outcome.alerts) == 1 and planned.number in outcome.alerts[0]
    assert outcome.leave.status == "accepted"


def test_entitlement_takes_half_days_and_is_journaled(direction, technicien):
    assert leave.save_entitlement(
        technicien, 2026, Decimal("25.5"), Decimal("-1.5"), actor=direction
    )
    assert not leave.save_entitlement(
        technicien, 2026, Decimal("25.5"), Decimal("-1.5"), actor=direction
    )
    row = LeaveEntitlement.objects.get(employee=technicien, year=2026)
    assert (row.days, row.carryover, row.updated_by) == (
        Decimal("25.5"),
        Decimal("-1.5"),
        direction,
    )
    entry = AuditEntry.objects.get(action="leave.entitlement")
    assert (entry.field, entry.old_value, entry.new_value) == ("2026", "", "25.5/-1.5")
    with pytest.raises(ValidationError):
        leave.save_entitlement(technicien, 2026, Decimal("25.25"), Decimal("0"), actor=direction)


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_overlapping_requests_never_both_pass(technicien):
    monday = next_monday()
    outcomes = race(
        lambda: _request(technicien, monday, monday + timedelta(days=2)).pk,
        lambda: _request(technicien, monday + timedelta(days=1)).pk,
    )
    assert outcomes["second"] == [
        leave.OVERLAP.format(when=f"du {monday:%d.%m.%Y} au {monday + timedelta(days=2):%d.%m.%Y}")
    ]
    assert list(LeaveRequest.objects.values_list("pk", flat=True)) == [outcomes["first"]]


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_decisions_decide_once(direction, technicien):
    monday = next_monday()
    item = _request(technicien, monday)
    outcomes = race(
        lambda: leave.accept(item.pk, actor=direction).leave.status,
        lambda: leave.refuse(item.pk, actor=direction).status,
    )
    assert outcomes == {"first": "accepted", "second": [leave.ALREADY_DECIDED]}
    assert Absence.objects.count() == 1


def test_the_absences_page_names_an_accepted_leave(direction, technicien, monday, login_client):
    """E-B1 (décision 21, D-394) : seules les vacances acceptées sont déduites du solde ; la page
    « Absences » le dit. L'absence d'un congé accepté s'y lit « Vacances » ou « Congé spécial » et
    se retire par le congé ; un « Congé » noté sur la page dit qu'il n'est pas déduit."""
    holiday = _request(technicien, monday)
    leave.accept(holiday.pk, actor=direction)
    special = _request(technicien, monday + timedelta(days=7), kind="conge")
    leave.accept(special.pk, actor=direction)
    noted = add_absence(
        worker=technicien,
        start_date=monday + timedelta(days=14),
        end_date=monday + timedelta(days=14),
        period="journee",
        reason="conge",
        actor=direction,
    ).absence
    page = login_client(direction).get(reverse("planning:absences")).content.decode()
    assert "· Vacances</p>" in page and "· Congé spécial</p>" in page
    assert "· Congé (pas déduit des vacances)</p>" in page
    assert page.count("Se retire avec le congé, dans « Congés / Vacances ».") == 2
    assert reverse("planning:absence_remove", args=[noted.pk]) in page
    for item in (holiday, special):
        item.refresh_from_db()
        assert reverse("planning:absence_remove", args=[item.absence_id]) not in page
    # La saisie s'ouvre par « Ajouter une absence » quand la liste en a (R-33, R-118).
    adding = login_client(direction).get(reverse("planning:absences") + "?ajouter").content.decode()
    assert f'href="{reverse("staff:leave")}">« Congés / Vacances »</a>' in adding
