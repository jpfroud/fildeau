"""Heures de plusieurs chantiers d'un coup (lot F15, research.md R2, tâche T5 de la revue, R5).

``SiteHours.many`` porte seule la règle du lot F6 (D-271) ; le tableau « Chantiers » la lit pour
toutes ses lignes en un nombre fixe de requêtes. Valeurs attendues écrites à la main (journée de
base de 8 h, étapes du lundi au mercredi de la semaine du critère). Données fictives seulement.
"""

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.timesheets import overtime, sites
from apps.worksites import hours as registry
from apps.worksites import services as worksites
from tests.worksites import make

from .conftest import AFTER_WEEK, WEEK, at, entered

pytestmark = pytest.mark.django_db

MONDAY, TUESDAY, WEDNESDAY = WEEK, WEEK + timedelta(days=1), WEEK + timedelta(days=2)
Hours = registry.WorksiteHours


def _many(found, now=AFTER_WEEK):
    return sites.PROVIDER.many(found, now)


@pytest.fixture
def site(bureau, worker):
    """Étape du lundi au mercredi qui compte Tom."""
    site = make.worksite(bureau, name="Villa des Heures")
    make.step(site, bureau, start=MONDAY, end=WEDNESDAY, team=[worker])
    return site


def test_two_sites_share_the_monday_of_their_common_worker(clock, site, bureau, worker, worker_b):
    """Lundi, Tom est dans les deux chantiers (4 h chacun) ; Lou, dans un seul (8 h)."""
    other = make.worksite(bureau, name="Atelier Partagé")
    make.step(other, bureau, start=MONDAY, end=MONDAY, team=[worker, worker_b])
    make.step(other, bureau, label="Finitions", start=MONDAY, end=MONDAY, team=[worker])
    assert _many([site, other]) == {
        site.pk: Hours("20 h", (("Tom Terrain", "20 h"),), minutes=20 * 60),
        other.pk: Hours("12 h", (("Lou Lavabo", "8 h"), ("Tom Terrain", "4 h")), minutes=12 * 60),
    }


def test_a_cancelled_site_counts_until_the_day_before(clock, site, bureau, worker):
    other = make.worksite(bureau, name="Atelier Annulé")
    make.step(other, bureau, start=MONDAY, end=WEDNESDAY, team=[worker])
    clock(at(TUESDAY, 9))
    worksites.cancel(other, actor=bureau)
    clock(AFTER_WEEK)
    other.refresh_from_db()
    assert _many([other, site]) == {
        other.pk: Hours("4 h", (("Tom Terrain", "4 h"),), minutes=4 * 60),
        site.pk: Hours("20 h", (("Tom Terrain", "20 h"),), minutes=20 * 60),
    }


def test_removed_future_teamless_and_stepless_sites_give_nothing(clock, site, bureau, worker):
    removed = make.worksite(bureau, name="Atelier Retiré")
    step = make.step(removed, bureau, start=MONDAY, end=MONDAY, team=[worker])
    worksites.remove_step(step, actor=bureau)
    later = make.worksite(bureau, name="Plus tard")
    make.step(later, bureau, start=AFTER_WEEK.date() + timedelta(days=7), team=[worker])
    alone = make.worksite(bureau, name="Sans équipe")
    make.step(alone, bureau, start=MONDAY, end=WEDNESDAY)
    bare = make.worksite(bureau, name="Sans étape")
    nothing = Hours("0 h", minutes=0)
    assert _many([site, removed, later, alone, bare]) == {
        site.pk: Hours("24 h", (("Tom Terrain", "24 h"),), minutes=24 * 60),
        removed.pk: nothing,
        later.pk: nothing,
        alone.pk: nothing,
        bare.pk: nothing,
    }


def test_hours_noted_for_a_site_are_added_to_it_only(clock, site, bureau, worker, worker_b):
    """Tom : 24 h + 12 h notées pour la villa ; Lou : mardi à l'atelier (8 h) + 1 h 30 notée."""
    other = make.worksite(bureau, name="Atelier Noté")
    make.step(other, bureau, start=TUESDAY, end=TUESDAY, team=[worker_b])
    overtime.add(worker, actor=bureau, day=MONDAY, minutes=720, worksite=site)
    overtime.add(worker_b, actor=bureau, day=TUESDAY, minutes=90, worksite=other)
    gone = overtime.add(worker_b, actor=bureau, day=TUESDAY, minutes=60, worksite=other)
    overtime.remove(gone.pk, actor=bureau)
    assert _many([site, other]) == {
        site.pk: Hours("36 h", (("Tom Terrain", "36 h"),), minutes=36 * 60),
        other.pk: Hours("9 h 30", (("Lou Lavabo", "9 h 30"),), minutes=9 * 60 + 30),
    }


def test_one_site_reads_the_same_as_many(clock, site, bureau, worker, worker_b):
    other = make.worksite(bureau, name="Atelier Partagé")
    make.step(other, bureau, start=MONDAY, end=TUESDAY, team=[worker, worker_b])
    found = _many([site, other])
    for each in (site, other):
        assert sites.PROVIDER.of(each, AFTER_WEEK) == found[each.pk]
        assert registry.of(each, AFTER_WEEK) == found[each.pk]
    assert registry.many([site, other], AFTER_WEEK) == found


def test_no_site_reads_nothing():
    with CaptureQueriesContext(connection) as captured:
        assert _many([]) == {}
    assert len(captured) == 0


def _sites(bureau, people, count, start=0):
    found = []
    for index in range(start, start + count):
        found_site = make.worksite(bureau, name=f"Chantier {index}")
        team = [people[index % len(people)], people[(index + 1) % len(people)]]
        make.step(found_site, bureau, start=MONDAY, end=WEDNESDAY, team=team)
        make.step(found_site, bureau, label="Reprise", start=TUESDAY, end=TUESDAY, team=team[:1])
        overtime.add(team[0], actor=bureau, day=MONDAY, minutes=30, worksite=found_site)
        found.append(found_site)
    return found


def _queries(found) -> int:
    with CaptureQueriesContext(connection) as captured:
        _many(found)
    return len(captured)


def test_a_fixed_number_of_reads_for_3_and_30_sites(clock, bureau, worker, make_user):
    people = [worker] + [
        entered(make_user(f"tech{n}", "technicien", is_field_worker=True)) for n in range(5)
    ]
    few = _sites(bureau, people, 3)
    small = _queries(few)
    more = few + _sites(bureau, people, 27, start=3)
    assert _queries(more) == small
