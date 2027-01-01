"""Dates implausibles d'un congé (D-885), congés d'une personne qui passe sur le terrain (D-886),
solde d'une année en partie effacée et congés après un départ (D-893)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from apps.accounts import open_work
from apps.core.dates import OUT_OF_RANGE
from apps.interventions.models import Absence
from apps.staff import balance, leave, purge
from apps.staff.models import LeaveRequest, LeaveStatus
from tests.worksites import make

pytestmark = pytest.mark.django_db
END = date(9999, 12, 31)


def _data(start, end=None):
    return {
        "kind": "vacances",
        "start_date": start,
        "end_date": end or start,
        "period": "journee",
        "note": "",
    }


@pytest.mark.parametrize("day", [date(26, 3, 2), END])
def test_an_implausible_date_is_refused_everywhere(login_client, technicien, direction, day):
    boss, sent = login_client(direction), _data(day.isoformat())
    pages = [
        login_client(technicien).post(reverse("staff:my_leave_new"), sent),
        boss.post(reverse("staff:leave_add", args=[technicien.pk]), sent),
        boss.post(
            reverse("staff:closure_add"),
            {"start_date": sent["start_date"], "end_date": sent["end_date"], "label": "Essai"},
        ),
    ]
    for page in pages:
        assert page.status_code == 200 and OUT_OF_RANGE in page.content.decode()
    assert not LeaveRequest.objects.exists()


def test_a_request_already_saved_out_of_range_breaks_no_page(
    login_client, technicien, direction, bureau
):
    row = LeaveRequest.objects.create(
        employee=technicien,
        kind="vacances",
        start_date=END,
        end_date=END,
        period="journee",
        status=LeaveStatus.PENDING,
        created_by=technicien,
    )
    boss = login_client(direction)
    for client, url in (
        (login_client(technicien), reverse("staff:my_leave")),
        (boss, reverse("staff:detail", args=[technicien.pk])),
        (boss, reverse("staff:employee_leave", args=[technicien.pk])),
        (boss, reverse("staff:leave")),
        (login_client(bureau), reverse("staff:leave")),
    ):
        assert client.get(url).status_code == 200, url
    leave.refuse(row.pk, actor=direction)  # elle se retire comme une autre


def _to_field(client, person):
    url = reverse("accounts:detail", args=[person.pk])
    form = client.get(url).context["form"]
    data = {name: form[name].value() for name in form.fields if form[name].value() is not None}
    return client.post(url, data | {"is_field_worker": "on"})


def test_accepted_leaves_reach_the_planning_when_someone_joins_the_field(
    login_client, bureau, direction
):
    free, taken = make.workday(7), make.workday(14)
    for day in (free, taken):
        leave.add_leave(bureau, _data(day), actor=direction)
    Absence.objects.create(
        worker=bureau,
        start_date=taken,
        end_date=taken,
        period="journee",
        reason="formation",
        created_by=direction,
    )
    response = _to_field(login_client(direction), bureau)
    bureau.refresh_from_db()
    assert bureau.is_field_worker
    saved = LeaveRequest.objects.get(start_date=free)
    assert saved.absence is not None and saved.absence.start_date == free
    assert LeaveRequest.objects.get(start_date=taken).absence is None
    told = [str(message) for message in get_messages(response.wsgi_request)]
    assert any("n'est pas au planning" in text and f"{taken:%d.%m.%Y}" in text for text in told)


def test_a_past_leave_stays_out_of_the_planning(login_client, bureau, direction):
    past = timezone.localdate() - timedelta(days=10)
    leave.add_leave(bureau, _data(past), actor=direction)
    _to_field(login_client(direction), bureau)
    assert not Absence.objects.exists()


def test_a_year_partly_erased_shows_no_balance(technicien, direction, monkeypatch):
    for year in (2024, 2026):
        leave.save_entitlement(technicien, year, Decimal(25), Decimal(0), actor=direction)
    monkeypatch.setattr(timezone, "localdate", lambda *args: date(2026, 6, 15))
    assert balance.balance(technicien.pk, 2024).entitlement == 25
    purge.save_retention(2, actor=direction)
    assert balance.balance(technicien.pk, 2024).entitlement is None
    assert balance.balance(technicien.pk, 2026).entitlement == 25


def test_leaves_after_the_last_day_are_still_in_their_name(technicien, direction):
    leaving = timezone.localdate() + timedelta(days=20)
    for day in (leaving - timedelta(days=5), leaving + timedelta(days=5)):
        leave.add_leave(technicien, _data(day), actor=direction)
    assert not any(group.anchor == "conges-apres" for group in open_work.of(technicien))
    technicien.last_day = leaving
    technicien.save(update_fields=["last_day"])
    found = next(group for group in open_work.of(technicien) if group.anchor == "conges-apres")
    assert found.count == 1 and found.label == "congé accepté après son départ"
