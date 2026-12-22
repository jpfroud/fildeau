"""Vacances d'un temps partiel (lot L6, D-542, FR-042) : un congé ne prend que les demi-journées
travaillées de la personne, d'après ses jours de travail (D-268). Sans réglage, rien ne change.
Le même calcul partout : aperçu du formulaire, solde, demande à décider, listes. Données fictives.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.interventions.schedules import ALL, HalfDays
from apps.staff import balance, leave
from tests.staff.conftest import leave_data, next_monday
from tests.staff.test_balance import _leave
from tests.staff.test_leave_pages import NEW, RIGHTS, _right, _text
from tests.staff.test_schedules import part_time

pytestmark = pytest.mark.django_db

MONDAY, FRIDAY, SUNDAY = date(2027, 3, 1), date(2027, 3, 5), date(2027, 3, 7)
HELP = (
    "Temps partiel : comptez en jours de travail de la personne, par exemple 20 pour cinq "
    "semaines de quatre jours."
)


def _always(half: HalfDays):
    return lambda day: half


@pytest.mark.parametrize(
    ("half", "period", "counted"),
    [
        (ALL, "journee", "5"),
        (ALL, "matin", "2.5"),
        (HalfDays(True, False), "journee", "2.5"),
        (HalfDays(True, False), "matin", "2.5"),
        (HalfDays(True, False), "apres_midi", "0"),
        (HalfDays(False, False), "journee", "0"),
    ],
)
def test_only_the_worked_half_days_count(half, period, counted):
    found = balance.counted_days(MONDAY, SUNDAY, period, {}, _always(half))
    assert found == Decimal(counted)


def test_a_week_of_four_days_costs_four(direction, technicien, technicien_b):
    part_time(technicien, direction, date(2027, 1, 1))
    for person in (technicien, technicien_b):
        _right(person, 2027, "20", direction)
        _leave(person, MONDAY, FRIDAY)
        _leave(person, MONDAY + timedelta(days=7), FRIDAY + timedelta(days=7), status="pending")
    found = balance.balances([technicien.pk, technicien_b.pk], 2027)
    part, full = found[technicien.pk], found[technicien_b.pk]
    assert (part.taken, part.pending, part.remaining) == (4, 4, 16)
    assert (full.taken, full.pending, full.remaining) == (5, 5, 15)  # sans réglage : rien ne change


def test_the_days_of_the_moment_apply_and_a_holiday_is_not_taken_twice(
    direction, technicien, geneva
):
    """Congé à cheval sur un changement de jours de travail ; un férié du vendredi, déjà pas
    travaillé, ne retire rien de plus."""
    _right(technicien, 2027, "20", direction)
    part_time(technicien, direction, date(2027, 3, 8), wednesday_afternoon=False)
    _leave(technicien, MONDAY, date(2027, 3, 12))  # cinq jours, puis trois jours et demi
    assert balance.balance(technicien.pk, 2027).taken == Decimal("8.5")
    _leave(technicien, date(2027, 3, 22), date(2027, 3, 26))  # Vendredi saint le 26
    assert balance.balance(technicien.pk, 2027).taken == Decimal("12")


def test_the_same_number_everywhere(login_client, direction, bureau, technicien, monday):
    """Aperçu, demande, liste à décider, page de la personne, puis solde après la décision."""
    part_time(technicien, direction, monday - timedelta(days=30))
    _right(technicien, monday.year, "20", direction)
    friday = monday + timedelta(days=4)
    chosen = {
        "kind": "vacances",
        "start_date": monday.isoformat(),
        "end_date": friday.isoformat(),
        "period": "journee",
    }
    left = f"Restant {monday.year} : 20 jours, 16 après ce congé"
    client, own = login_client(direction), login_client(technicien)
    for page in (
        client.get(NEW, chosen | {"employee": technicien.pk}),
        client.get(reverse("staff:leave_add", args=[technicien.pk]), chosen),
        own.get(reverse("staff:my_leave_new"), chosen),
    ):
        text = _text(page)
        assert "4 jours à prendre sur le solde" in text and left in text
    request = leave.request_leave(leave_data(monday, friday), actor=technicien)
    asked = f"/employes/{technicien.pk}/conges/?annee={monday.year}"
    mine = f"/profil/conges/?annee={monday.year}"
    for reader, address in (
        (client, reverse("staff:leave")),
        (login_client(bureau), reverse("staff:leave")),
        (client, asked),
        (own, mine),
    ):
        text = _text(reader.get(address))
        assert "4 jours pris sur le solde" in text and left in text, address
    client.post(reverse("staff:leave_accept", args=[request.pk]))
    for reader, address in ((client, asked), (own, mine)):
        assert "Pris4 jours Restant16 jours" in _text(reader.get(address)), address


def test_a_colleague_changes_nothing(login_client, direction, technicien, technicien_b, monday):
    """Chacun son réglage : le formulaire d'une personne ne lit pas celui d'une autre."""
    part_time(technicien, direction, monday - timedelta(days=30))
    chosen = {
        "kind": "vacances",
        "start_date": monday.isoformat(),
        "end_date": (monday + timedelta(days=4)).isoformat(),
        "period": "journee",
        "employee": technicien.pk,
    }
    page = _text(login_client(technicien_b).get(reverse("staff:my_leave_new"), chosen))
    assert "5 jours à prendre sur le solde" in page


def test_the_right_says_how_to_count_a_part_time(login_client, direction, technicien):
    client = login_client(direction)
    person = client.get(reverse("staff:employee_leave", args=[technicien.pk]))
    for page in (person, client.get(RIGHTS)):
        assert HELP in _text(page)


def test_the_reads_stay_fixed(login_client, direction, make_user, django_assert_num_queries):
    people = [make_user(f"partiel.{index}", role="technicien") for index in range(6)]
    monday = next_monday()
    client = login_client(direction)

    def reads() -> int:
        with CaptureQueriesContext(connection) as captured:
            assert client.get(reverse("staff:leave")).status_code == 200
        return len(captured)

    counts = []
    for person in people:
        part_time(person, direction, monday - timedelta(days=30))
        _right(person, monday.year, "20", direction)
        leave.request_leave(leave_data(monday), actor=person)
        counts.append(reads())
    assert len(set(counts[1:])) == 1, counts
    with django_assert_num_queries(5):  # droits, congés, jours de travail, réglages, fermetures
        balance.balances([person.pk for person in people], monday.year)
