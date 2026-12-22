"""Heures d'un chantier selon le moment de ses étapes (spec 024, US4, FR-014, D-498 ;
research.md R8 ; revue technique RV7 et RV8).

Horaires des essais : de 7:30 à 12:00 et de 13:00 à 16:30 (8 h), le lundi de la semaine du
critère ; dates et heures fixes (``clock``).
"""

from datetime import time

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.core.models import WorkingDay
from apps.timesheets import sites, weeks
from apps.worksites import services as worksites
from tests import factories
from tests.worksites import make

from .conftest import AFTER_WEEK, WEEK, at, hours_entry, set_company_hours

pytestmark = pytest.mark.django_db

MONDAY = WEEK


def _minutes(site) -> int:
    return sites.PROVIDER.of(site, AFTER_WEEK).minutes


def _site(bureau, name, team, slot="journee", start_time=None, end_time=None):
    site = make.worksite(bureau, name=name)
    worksites.add_step(
        site,
        actor=bureau,
        label="Gros œuvre",
        start_date=MONDAY,
        end_date=MONDAY,
        team=team,
        slot=slot,
        start_time=start_time,
        end_time=end_time,
    )
    return site


def _job(bureau, worker):
    return factories.planned(bureau, [worker], MONDAY, "apres_midi")


def test_the_morning_and_the_afternoon_give_4_h_30_and_3_h_30(clock, bureau, worker):
    """US4, scénario 1."""
    workshop = _site(bureau, "Atelier", [worker], "matin")
    villa = _site(bureau, "Villa", [worker], "apres_midi")
    assert (_minutes(workshop), _minutes(villa)) == (270, 210)


def test_a_morning_only_day_gives_nothing_to_an_afternoon_step(clock, bureau, worker):
    """US4, scénario 2 : le lundi n'a que son matin ; l'étape de l'après-midi ne reçoit rien."""
    set_company_hours((time(7, 30), time(12), None, None))
    villa = _site(bureau, "Villa", [worker], "apres_midi")
    assert _minutes(villa) == 0


def test_steps_at_the_same_moment_share_it_equally(clock, bureau, worker):
    first = _site(bureau, "Atelier", [worker], "matin")
    second = _site(bureau, "Villa", [worker], "matin")
    whole = _site(bureau, "Dépôt", [worker])
    # Le matin à trois, l'après-midi au chantier de la journée seul.
    assert (_minutes(first), _minutes(second), _minutes(whole)) == (90, 90, 90 + 210)


def test_precise_hours_count_their_own_window(clock, bureau, worker):
    villa = _site(bureau, "Villa", [worker], "heure", time(10), time(15, 30))
    assert _minutes(villa) == 120 + 150  # 10:00–12:00 et 13:00–15:30


def test_an_afternoon_intervention_leaves_the_morning_alone(clock, bureau, worker):
    workshop = _site(bureau, "Atelier", [worker], "matin")
    villa = _site(bureau, "Villa", [worker], "apres_midi")
    hours_entry(_job(bureau, worker), worker, MONDAY, time(13), time(15))
    assert (_minutes(workshop), _minutes(villa)) == (270, 90)


def test_durations_without_hours_reduce_each_part_pro_rata(clock, bureau, worker):
    workshop = _site(bureau, "Atelier", [worker], "matin")
    villa = _site(bureau, "Villa", [worker], "apres_midi")
    hours_entry(_job(bureau, worker), worker, MONDAY, minutes=60)
    # 7 h à répartir : 7 h × 4 h 30 / 8 h et 7 h × 3 h 30 / 8 h, arrondis à la minute.
    assert (_minutes(workshop), _minutes(villa)) == (236, 184)


def test_a_validated_week_keeps_its_total_and_splits_by_its_live_ranges(
    clock, direction, bureau, worker
):
    workshop = _site(bureau, "Atelier", [worker], "matin")
    villa = _site(bureau, "Villa", [worker], "apres_midi")
    weeks.validate([worker.pk], WEEK, actor=direction, now=AFTER_WEEK)
    WorkingDay.objects.filter(weekday=0).update(afternoon_end=time(18, 30))
    # 8 h validées, réparties selon les plages du calcul du moment : 4 h 30 et 5 h 30.
    assert (_minutes(workshop), _minutes(villa)) == (216, 264)


def test_without_any_free_range_the_day_is_shared_equally(clock, direction, bureau, worker):
    workshop = _site(bureau, "Atelier", [worker], "matin")
    villa = _site(bureau, "Villa", [worker], "apres_midi")
    weeks.validate([worker.pk], WEEK, actor=direction, now=AFTER_WEEK)
    # Saisie ajoutée après la validation : le calcul du moment n'a plus de plage libre.
    hours_entry(_job(bureau, worker), worker, MONDAY, time(7, 30), time(16, 30))
    assert (_minutes(workshop), _minutes(villa)) == (240, 240)


def test_all_day_steps_split_the_day_as_before(clock, bureau, worker):
    """RV7 : « Toute la journée » partout, parts égales, comme avant la spécification 024."""
    first = _site(bureau, "Atelier", [worker])
    second = _site(bureau, "Villa", [worker])
    assert (_minutes(first), _minutes(second)) == (240, 240)


def test_moments_add_no_read(clock, bureau, worker, worker_b):
    """RV8 : les horaires sont ceux que la feuille lit déjà."""
    plain = _site(bureau, "Atelier", [worker, worker_b])

    def reads(site) -> int:
        with CaptureQueriesContext(connection) as captured:
            sites.PROVIDER.of(site, AFTER_WEEK)
        return len(captured)

    before = reads(plain)
    timed = _site(bureau, "Villa", [worker, worker_b], "heure", time(10), time(15, 30))
    assert reads(timed) == before


def test_today_splits_only_the_hours_already_passed(clock, bureau, worker):
    """Revue GStack (essais) : le jour même à 10:00, les 2 h 30 déjà passées sont celles du
    matin ; l'étape de l'après-midi n'en reçoit encore rien."""
    now = at(MONDAY, 10)
    clock(now)
    workshop = _site(bureau, "Atelier", [worker], "matin")
    villa = _site(bureau, "Villa", [worker], "apres_midi")
    parts = (sites.PROVIDER.of(workshop, now).minutes, sites.PROVIDER.of(villa, now).minutes)
    assert parts == (150, 0)
