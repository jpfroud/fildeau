"""Rouvrir un accès ne rouvre jamais une session d'avant (D-881, TM-166) : chaque façon de le
faire. Une nouvelle façon s'ajoute à ``WAYS``. Données fictives, dates figées."""

from datetime import date

import pytest
from django.urls import reverse

from apps.staff import departures
from apps.staff.models import Employee
from tests import factories
from tests.conftest import PASSWORD
from tests.subcontractors.conftest import GenevaClock, activate_two_factor

pytestmark = pytest.mark.django_db

LAST_DAY = date(2026, 12, 31)
LATER = date(2027, 1, 31)


@pytest.fixture(autouse=True)
def geneva(monkeypatch):
    clock = GenevaClock(monkeypatch)
    clock.set(2026, 12, 30, 14)
    return clock


@pytest.fixture
def employee(technicien):
    Employee.objects.update_or_create(user=technicien, defaults={"start_date": date(2020, 6, 1)})
    return technicien


@pytest.fixture
def subcontractor(bureau):
    person = factories.subcontractor(factories.company(bureau), password=PASSWORD)
    person.access_ends_on = LAST_DAY
    person.save()
    activate_two_factor(person)
    return person


def _inside(client) -> bool:
    return client.get(reverse("accounts:profile")).status_code == 200


def _later_date(person, boss):
    return boss.post(reverse("staff:departure", args=[person.pk]), {"last_day": LATER.isoformat()})


def _reinstate(person, boss):
    return boss.post(
        reverse("staff:reinstate", args=[person.pk]), {"last_day": LAST_DAY.isoformat()}
    )


def _reactivate(person, boss):
    return boss.post(reverse("accounts:reactivate", args=[person.pk]))


WAYS = [_later_date, _reinstate, _reactivate]


@pytest.mark.parametrize("night", [False, True], ids=["avant la nuit", "après la nuit"])
@pytest.mark.parametrize("way", WAYS)
def test_an_employee_back_signs_in_again(geneva, employee, direction, login_client, way, night):
    departures.archive(employee, LAST_DAY, actor=direction)
    old = login_client(employee)
    assert _inside(old)
    geneva.set(2027, 1, 1, 0, 30)
    if night:
        assert departures.close_ended(date(2027, 1, 1)) == 1
    assert way(employee, login_client(direction)).status_code == 302
    employee.refresh_from_db()
    assert employee.still_here()
    assert not _inside(old)
    geneva.set(2027, 1, 1, 0, 31)
    assert _inside(login_client(employee))


def test_an_account_reactivated_signs_in_again(geneva, employee, direction, login_client):
    old = login_client(employee)
    boss = login_client(direction)
    boss.post(reverse("accounts:deactivate", args=[employee.pk]))
    _reactivate(employee, boss)
    employee.refresh_from_db()
    assert employee.still_here()
    assert not _inside(old)


def _prolong(person, office, day, **extra):
    page = office.get(reverse("subcontractors:edit", args=[person.pk]))
    data = {
        name: value for name, value in page.context["form"].initial.items() if value is not None
    }
    return office.post(
        reverse("subcontractors:edit", args=[person.pk]),
        data | {"fin_acces": day.isoformat()} | extra,
    )


def test_a_subcontractor_prolonged_after_the_end_signs_in_again(
    geneva, subcontractor, bureau, login_client
):
    old = login_client(subcontractor)
    assert _inside(old)
    geneva.set(2027, 1, 3, 9)
    _prolong(subcontractor, login_client(bureau), LATER)
    subcontractor.refresh_from_db()
    assert subcontractor.access_ends_on == LATER
    assert not _inside(old)
    geneva.set(2027, 1, 3, 9, 1)
    assert _inside(login_client(subcontractor))


def test_a_date_moved_before_the_end_keeps_the_session(
    geneva, employee, subcontractor, direction, bureau, login_client
):
    departures.archive(employee, LAST_DAY, actor=direction)
    worker, outsider = login_client(employee), login_client(subcontractor)
    _later_date(employee, login_client(direction))
    _prolong(subcontractor, login_client(bureau), LATER)
    subcontractor.refresh_from_db()
    assert subcontractor.access_ends_on == LATER
    assert _inside(worker) and _inside(outsider)
