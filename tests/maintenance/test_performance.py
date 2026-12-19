"""Charge et lectures bornées (SC-005 ; revue technique R14).

500 entretiens actifs dont 50 dus : un passage en moins d'une minute ; les entretiens sans
échéance due ne coûtent aucune lecture ; dix ans d'échéances servies (rythmes d'un jour, d'une
semaine, d'un mois) ne coûtent pas plus de lectures qu'une année ; un rythme changé sur une date
déjà servie ne la recrée pas et ne saute aucune échéance.
"""

import datetime
import itertools
import time

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.interventions.models import Intervention, Kind
from apps.maintenance import generate, services
from apps.maintenance.models import MaintenanceRule, Occurrence
from tests import factories

pytestmark = pytest.mark.django_db

D = datetime.date
AUG_1 = D(2027, 8, 1)
NUMBERS = itertools.count(1)


def _rules(bureau, count: int, first_due: datetime.date) -> None:
    place, requester = factories.location(), factories.requester()
    MaintenanceRule.objects.bulk_create(
        MaintenanceRule(
            location=place,
            requester=requester,
            subject=f"Entretien fictif {number}",
            description="Entretien fictif.",
            every=6,
            unit="month",
            first_due=first_due,
            counts_from=first_due,
            created_by=bureau,
        )
        for number in range(count)
    )


def _queries(day: datetime.date):
    with CaptureQueriesContext(connection) as queries:
        summary = generate.run(day)
    return len(queries), summary


def test_rules_without_a_due_date_cost_no_read(bureau):
    _rules(bureau, 10, D(2027, 12, 31))  # demandes le 01.12.2027
    few, _ = _queries(AUG_1)
    _rules(bureau, 490, D(2027, 12, 31))
    many, summary = _queries(AUG_1)
    assert (many, summary.created) == (few, [])


def test_five_hundred_rules_fifty_due_in_less_than_a_minute(bureau):
    _rules(bureau, 450, D(2027, 12, 31))
    _rules(bureau, 50, D(2027, 8, 31))
    idle, _ = _queries(D(2027, 7, 1))
    started = time.monotonic()
    _, summary = _queries(AUG_1)
    assert time.monotonic() - started < 60
    assert (len(summary.created), summary.errors, summary.deferred) == (50, 0, 0)
    again, second = _queries(AUG_1)
    assert (again, second.created) == (idle, [])


def _step(unit: str, day: datetime.date) -> datetime.date:
    if unit == "day":
        return day + datetime.timedelta(days=1)
    if unit == "week":
        return day + datetime.timedelta(weeks=1)
    return D(day.year + day.month // 12, day.month % 12 + 1, 1)  # le 1er du mois suivant


def _serve(bureau, rule, after: datetime.date | None, last: datetime.date) -> None:
    """Échéances servies en bloc, du lendemain de ``after`` (ou de la première) à ``last``."""
    dues, day = [], rule.first_due
    while day <= last:
        if after is None or day > after:
            dues.append(day)
        day = _step(rule.unit, day)
    jobs = Intervention.objects.bulk_create(
        Intervention(
            number=f"1999-{next(NUMBERS):06d}",
            requester=rule.requester,
            location=rule.location,
            subject=rule.subject,
            description=rule.description,
            kind=Kind.ENTRETIEN,
            due_date=due,
            created_by=bureau,
        )
        for due in dues
    )
    Occurrence.objects.bulk_create(
        Occurrence(rule=rule, due_date=job.due_date, intervention=job) for job in jobs
    )


@pytest.mark.parametrize("unit", ["day", "week", "month"])
def test_ten_years_of_served_dates_cost_no_more_reads(bureau, unit):
    rule = factories.maintenance_rule(bureau, every=1, unit=unit, first_due=D(2017, 8, 1))
    # Un an servi (jusqu'à un mois après le jour du passage : rien de dû ce jour-là).
    _serve(bureau, rule, None, D(2018, 9, 1))
    one_year, summary = _queries(D(2018, 8, 1))
    assert summary.created == []
    _serve(bureau, rule, D(2018, 9, 1), D(2027, 9, 1))
    ten_years, summary = _queries(AUG_1)
    assert summary.created == []
    assert ten_years == one_year
    assert Occurrence.objects.filter(rule=rule).count() > {"day": 3600, "week": 500}.get(unit, 120)


def test_a_new_rhythm_on_a_served_date_skips_nothing(bureau, rule):
    """La demande du 31.08 existe ; le rythme passe à « toutes les 2 semaines » depuis le 31.08 :
    le 31.08 n'est pas recréé, le 14.09 est demandé le 31.08 (échéance précédente)."""
    generate.run(AUG_1)
    rule.refresh_from_db()
    services.update_rule(
        rule.pk,
        actor=bureau,
        version=rule.version,
        location=rule.location,
        requester=rule.requester,
        subject=rule.subject,
        description=rule.description,
        every=2,
        unit="week",
        next_due=D(2027, 8, 31),
        ends_on=None,
        lead_days=rule.lead_days,
        today=D(2027, 8, 5),
    )
    assert generate.run(D(2027, 8, 5)).created == []
    assert generate.run(D(2027, 8, 30)).created == []
    [job] = generate.run(D(2027, 8, 31)).created
    assert job.due_date == D(2027, 9, 14)
    dues = sorted(Occurrence.objects.filter(rule=rule).values_list("due_date", flat=True))
    assert dues == [D(2027, 8, 31), D(2027, 9, 14)]
