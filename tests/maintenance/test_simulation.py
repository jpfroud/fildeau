"""Trois ans de passages, deux par jour (SC-001 ; US2-3, US2-4 ; FR-003, FR-005).

Chaque demande est créée une seule fois, le jour même de sa création, jamais la veille ni le
lendemain ; les échéances restent au dernier jour du mois et reviennent au 29 février. Les dates
attendues sont calculées ici avec le seul module ``calendar``, sans le calendrier des entretiens.
"""

import calendar
import datetime

import pytest

from apps.interventions.models import Intervention, Kind
from apps.maintenance import generate
from apps.maintenance.models import Occurrence
from tests import factories

pytestmark = pytest.mark.django_db

D = datetime.date
DAY = datetime.timedelta(days=1)
LEAD = datetime.timedelta(days=30)


def _month_end(year: int, month: int) -> datetime.date:
    return D(year, month, calendar.monthrange(year, month)[1])


def _with_creation(dues: list[datetime.date]) -> list[tuple[datetime.date, datetime.date]]:
    """Jour de création : 30 jours avant, jamais avant l'échéance précédente."""
    return [
        (due, max(due - LEAD, dues[index - 1]) if index else due - LEAD)
        for index, due in enumerate(dues)
    ]


def _served() -> dict[int, list[datetime.date]]:
    found: dict[int, list[datetime.date]] = {}
    for pk, due in Occurrence.objects.order_by("rule_id", "due_date").values_list(
        "rule_id", "due_date"
    ):
        found.setdefault(pk, []).append(due)
    return found


def _simulate(start, end, expected) -> None:
    day = start
    while day <= end:
        generate.run(day)
        generate.run(day)
        served = _served()
        for pk, dues in expected.items():
            assert served.get(pk, []) == [due for due, created in dues if created <= day], (
                pk,
                day,
            )
        day += DAY


def test_three_years_with_two_passes_a_day(bureau):
    place = factories.location()
    every_six = factories.maintenance_rule(bureau, place)  # tous les 6 mois depuis le 31.08.2027
    monthly = factories.maintenance_rule(
        bureau, place, every=1, unit="month", first_due=D(2027, 1, 31), counts_from=D(2027, 1, 1)
    )
    yearly = factories.maintenance_rule(
        bureau, place, every=1, unit="year", first_due=D(2028, 2, 29), counts_from=D(2027, 1, 1)
    )
    expected = {
        every_six.pk: _with_creation(
            [D(2027, 8, 31), D(2028, 2, 29), D(2028, 8, 31), D(2029, 2, 28), D(2029, 8, 31)]
        ),
        monthly.pk: _with_creation(
            [_month_end(year, month) for year in (2027, 2028, 2029) for month in range(1, 13)]
        ),
        yearly.pk: _with_creation([D(2028, 2, 29), D(2029, 2, 28)]),
    }
    # Repères écrits à la main : février 2027 demandé le 31.01 (échéance précédente), le
    # 29.02.2028 le 30.01.2028, le 28.02.2029 le 29.01.2029.
    assert expected[monthly.pk][1] == (D(2027, 2, 28), D(2027, 1, 31))
    assert expected[yearly.pk] == [
        (D(2028, 2, 29), D(2028, 1, 30)),
        (D(2029, 2, 28), D(2029, 1, 29)),
    ]
    _simulate(D(2027, 1, 1), D(2029, 12, 31), expected)
    total = sum(len(dues) for dues in expected.values())
    assert Intervention.objects.filter(kind=Kind.ENTRETIEN).count() == total == 43


def test_the_29_february_comes_back_in_2032(bureau):
    """« Tous les ans » depuis le 29.02.2028 : 28.02 les années ordinaires, de nouveau le 29.02
    en 2032, demandé le 30.01.2032 et pas avant."""
    rule = factories.maintenance_rule(
        bureau, every=1, unit="year", first_due=D(2028, 2, 29), counts_from=D(2031, 12, 1)
    )
    _simulate(D(2031, 12, 1), D(2032, 3, 31), {rule.pk: [(D(2032, 2, 29), D(2032, 1, 30))]})
