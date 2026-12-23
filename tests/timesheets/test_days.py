"""Lecture groupée des journées (lot F6, T011 ; research.md R2, R12, critère SC-001, FR-014).

Semaine du lundi 21.12.2026 : chantier lundi, urgence de jour mardi, urgence de nuit
mercredi, congé jeudi, Noël vendredi (jour férié observé à Genève).
"""

from datetime import date, timedelta

import pytest
from django.utils import timezone

from apps.interventions.absences import add_absence
from apps.interventions.models import Assignment
from apps.staff.models import Employee, WorkSchedule
from apps.timesheets import days, rules
from apps.timesheets.models import Overtime, WeekValidation
from tests import factories
from tests.timesheets.conftest import AFTER_WEEK, WEEK, at, entered, fictitious_week

pytestmark = pytest.mark.django_db

SUNDAY = WEEK + timedelta(days=6)


def test_the_fictitious_week_gives_exactly_the_expected_totals(worker, bureau):
    fictitious_week(worker, bureau)
    sheet = days.read([worker], WEEK, SUNDAY, now=AFTER_WEEK)
    week = sheet.week(worker.pk, WEEK)
    assert [day.total for day in week] == [480, 480, 660, 0, 0, 0, 0]
    assert [day.kind for day in week[:5]] == [
        rules.WORK,
        rules.WORK,
        rules.WORK,
        rules.ABSENCE,
        rules.HOLIDAY,
    ]
    assert week[3].label == "Congé" and week[4].label == "Férié · Noël"
    assert [day.kind for day in week[5:]] == [rules.OFF, rules.OFF]
    totals = rules.totals(week)
    assert (totals.total, totals.extra, totals.inside) == (1620, 180, 90)
    assert sheet.notices == []


def test_the_same_number_of_queries_for_two_and_eight_people(
    worker, bureau, make_user, django_assert_num_queries
):
    people = [worker] + [
        entered(make_user(f"tech.{index}", role="technicien", last_name=f"Essai{index}"))
        for index in range(7)
    ]
    for person in people:
        fictitious_week(person, bureau)
    # Recette P50-1 (D-788) : deux de plus, la date choisie puis, sans elle, la plus ancienne
    # journée notée ; toujours le même nombre.
    with django_assert_num_queries(11):
        days.read(people[:2], WEEK, SUNDAY, now=AFTER_WEEK)
    with django_assert_num_queries(11):
        days.read(people, WEEK, SUNDAY, now=AFTER_WEEK)


def test_a_validated_week_is_read_from_its_snapshot_with_the_live_count_beside(
    worker, bureau, direction
):
    fictitious_week(worker, bureau)
    live = days.read([worker], WEEK, SUNDAY, now=AFTER_WEEK).week(worker.pk, WEEK)
    WeekValidation.objects.create(
        worker=worker,
        monday=WEEK,
        validated_by=direction,
        snapshot=rules.snapshot(live, hours_set=True, holidays_known=True),
    )
    # Après la validation, une absence change le calcul du moment, jamais le relevé.
    add_absence(
        worker=worker,
        start_date=WEEK,
        end_date=WEEK,
        period="journee",
        reason="autre",
        actor=bureau,
    )
    sheet = days.read([worker], WEEK, SUNDAY, now=AFTER_WEEK)
    monday = sheet.day(worker.pk, WEEK)
    assert monday.validated and monday.total == 480 and monday.kind == rules.WORK
    assert monday.live.kind == rules.ABSENCE and monday.differs
    assert not sheet.day(worker.pk, WEEK + timedelta(days=1)).differs
    assert sheet.validation(worker.pk, WEEK).validated_by == direction


def test_hours_of_a_cancelled_intervention_or_a_removed_worker_still_count(worker, bureau):
    job = fictitious_week(worker, bureau)
    factories.force_status(job, "annulee")
    Assignment.objects.filter(intervention=job).delete()
    week = days.read([worker], WEEK, SUNDAY, now=AFTER_WEEK).week(worker.pk, WEEK)
    assert rules.totals(week).total == 1620


def test_a_disabled_account_keeps_its_base_days_until_its_last_day(worker, bureau):
    """Recette R48-1 (D-647) : un compte fermé garde ses journées jusqu'à son dernier jour, le jour
    même tant que la purge de la nuit n'est pas passée ; après, ses heures saisies seulement."""
    fictitious_week(worker, bureau)

    def totals():
        week = days.read([worker], WEEK, SUNDAY, now=AFTER_WEEK).week(worker.pk, WEEK)
        return [day.total for day in week]

    active = totals()
    worker.is_active = False
    worker.save(update_fields=["is_active"])
    assert totals() == active
    Employee.objects.filter(user=worker).update(inactive_since=WEEK + timedelta(days=1))
    closed = totals()
    assert closed[0] == active[0] > 0 and closed[1:3] == [90, 180]


def test_before_the_start_date_nothing_is_based(worker):
    entered(worker, WEEK + timedelta(days=2))
    week = days.read([worker], WEEK, SUNDAY, now=AFTER_WEEK).week(worker.pk, WEEK)
    assert [day.kind for day in week[:3]] == [rules.BEFORE_START, rules.BEFORE_START, rules.WORK]
    assert [day.total for day in week[:3]] == [0, 0, 480]


@pytest.mark.parametrize(
    ("first", "last", "expected"),
    [
        (0, None, ""),
        (6, None, ""),
        (7, None, "Avant l'entrée"),
        (-700, 0, ""),
        (-700, -1, "Après le départ"),
        (-700, 30, ""),
    ],
    ids=["entrée lundi", "entrée dimanche", "entrée après", "parti lundi", "parti avant", "là"],
)
def test_a_week_is_outside_only_when_every_day_is(first, last, expected):
    """D-611 : du premier au dernier jour de la personne, comptés depuis le lundi de la semaine."""
    end = None if last is None else WEEK + timedelta(days=last)
    assert days.Employment(WEEK + timedelta(days=first), end).outside(WEEK) == expected


def test_the_time_in_the_company_runs_from_the_entry_to_the_day_before_the_purge(technicien):
    """Sans date d'entrée, depuis la création du compte ; la purge de la nuit pose la date qui suit
    le dernier jour (D-423), oubliée dès que le compte est de nouveau actif."""
    card = Employee.objects.filter(user=technicien)
    created = timezone.localdate(technicien.date_joined)
    assert days.employment(technicien) == days.Employment(created)
    card.update(start_date=WEEK, inactive_since=WEEK + timedelta(days=5))
    assert days.employment(technicien) == days.Employment(WEEK)
    technicien.is_active = False
    assert days.employment(technicien) == days.Employment(WEEK, WEEK + timedelta(days=4))
    card.update(inactive_since=None)
    # Purge pas encore passée : fermé aujourd'hui, son dernier jour (recette R48-6, D-647).
    assert days.employment(technicien) == days.Employment(WEEK, timezone.localdate())
    technicien.is_active = True
    assert days.employment(technicien) == days.Employment(WEEK)


def test_part_time_and_overtime(worker, direction, bureau):
    WorkSchedule.objects.create(
        employee=worker,
        valid_from=WEEK,
        created_by=direction,
        monday_afternoon=False,
        wednesday_morning=False,
        wednesday_afternoon=False,
    )
    Overtime.objects.create(worker=worker, day=WEEK, minutes=90, entered_by=bureau)
    week = days.read([worker], WEEK, SUNDAY, now=AFTER_WEEK).week(worker.pk, WEEK)
    assert (week[0].base, week[0].overtime, week[0].total, week[0].extra) == (270, 90, 360, 90)
    assert week[2].kind == rules.OFF and week[2].total == 0
    assert week[0].items[-1].text == "Heures supplémentaires 1 h 30, notées par Basile Bureau"


def test_today_counts_until_the_instant(worker):
    tuesday = WEEK + timedelta(days=1)
    sheet = days.read([worker], WEEK, SUNDAY, now=at(tuesday, 10, 0))
    assert sheet.day(worker.pk, tuesday).base == 150
    assert sheet.day(worker.pk, WEEK + timedelta(days=2)).total == 0


def test_notices_without_hours_or_canton(technicien):
    entered(technicien)
    sheet = days.read([technicien], WEEK, SUNDAY, now=AFTER_WEEK)
    assert sheet.notices == [days.HOURS_MISSING, days.HOLIDAYS_UNKNOWN]
    assert sheet.day(technicien.pk, WEEK).base == 0


def test_month_bounds():
    assert days.month_bounds(date(2026, 12, 9)) == (date(2026, 12, 1), date(2026, 12, 31))
    assert days.month_bounds(date(2027, 2, 1)) == (date(2027, 2, 1), date(2027, 2, 28))
    assert timezone.localdate(AFTER_WEEK) == WEEK + timedelta(days=8)
