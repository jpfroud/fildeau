"""Heures d'un chantier jusqu'à maintenant (lot F6, spec 015, US7, FR-032, D-264, research.md R7).

Part du jour = journée de base écoulée moins les heures d'intervention pendant les plages,
partagée entre les chantiers de la personne ce jour-là (étapes gardées, jours D-271) ; plus les
heures supplémentaires notées pour ce chantier ; total non plafonné ; chantier annulé compté
jusqu'à la veille de son annulation ; jour d'une semaine validée lu dans son relevé ; lectures en
nombre fixe. Données fictives seulement.
"""

from datetime import time, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.core.models import WorkingDay
from apps.timesheets import overtime, sites, weeks
from apps.worksites import hours as registry
from apps.worksites import services as worksites
from tests import factories
from tests.worksites import make

from .conftest import AFTER_WEEK, WEEK, at, entered, fictitious_week, hours_entry

pytestmark = pytest.mark.django_db

MONDAY, TUESDAY, WEDNESDAY = WEEK, WEEK + timedelta(days=1), WEEK + timedelta(days=2)
THURSDAY = WEEK + timedelta(days=3)
CHRISTMAS = WEEK + timedelta(days=4)


def _hours(site, now=AFTER_WEEK):
    return sites.PROVIDER.of(site, now)


@pytest.fixture
def site(bureau, worker):
    """Chantier dont l'étape du lundi au mercredi de la semaine du critère compte Tom."""
    site = make.worksite(bureau, name="Villa des Heures")
    make.step(site, bureau, start=MONDAY, end=WEDNESDAY, team=[worker])
    return site


def test_the_fictitious_week_gives_22_h_30(clock, site, bureau, worker):
    """US7, scénario 1 : 8 h + 6 h 30 + 8 h ; l'urgence de jour du mardi est retirée, celle du
    mercredi soir n'en fait pas partie."""
    fictitious_week(worker, bureau)
    assert _hours(site) == registry.WorksiteHours(
        "22 h 30", (("Tom Terrain", "22 h 30"),), minutes=22 * 60 + 30
    )


def test_the_provider_is_registered_and_the_office_panel_reads_it(clock, site, bureau, worker):
    fictitious_week(worker, bureau)
    assert registry.provider() is sites.PROVIDER
    assert registry.of(site, AFTER_WEEK).total == "22 h 30"


def test_only_open_days_count_d271(clock, bureau, worker):
    """Une étape du lundi au dimanche : le congé du jeudi ne donne rien, Noël et le week-end ne
    sont pas des jours du chantier."""
    fictitious_week(worker, bureau)
    site = make.worksite(bureau, name="Semaine entière")
    make.step(site, bureau, start=MONDAY, end=WEEK + timedelta(days=6), team=[worker])
    assert _hours(site).total == "22 h 30"


def test_a_day_is_shared_between_the_sites_of_that_day(clock, site, bureau, worker, worker_b):
    """US7, scénario 3 : lundi, Tom est aussi dans une étape d'un autre chantier."""
    other = make.worksite(bureau, name="Atelier Partagé")
    make.step(other, bureau, start=MONDAY, end=MONDAY, team=[worker, worker_b])
    make.step(other, bureau, label="Finitions", start=MONDAY, end=MONDAY, team=[worker])
    assert _hours(site).total == "20 h"  # 4 h + 8 h + 8 h
    assert _hours(other) == registry.WorksiteHours(
        "12 h", (("Lou Lavabo", "8 h"), ("Tom Terrain", "4 h")), minutes=12 * 60
    )


def test_removed_steps_do_not_count(clock, site, bureau, worker):
    other = make.worksite(bureau, name="Atelier Retiré")
    removed = make.step(other, bureau, start=MONDAY, end=MONDAY, team=[worker])
    worksites.remove_step(removed, actor=bureau)
    assert _hours(site).total == "24 h"
    assert _hours(other) == registry.WorksiteHours("0 h", minutes=0)
    mine = make.step(site, bureau, label="Doublon", start=MONDAY, end=MONDAY, team=[worker])
    assert _hours(site).total == "24 h"  # deux étapes du même chantier : une seule part
    worksites.remove_step(mine, actor=bureau)
    assert _hours(site).total == "24 h"


def test_a_cancelled_site_counts_until_its_cancellation(clock, site, bureau, worker):
    other = make.worksite(bureau, name="Atelier Annulé")
    make.step(other, bureau, start=MONDAY, end=WEDNESDAY, team=[worker])
    clock(at(TUESDAY, 9))
    worksites.cancel(other, actor=bureau)
    clock(AFTER_WEEK)
    other.refresh_from_db()
    assert _hours(other).total == "4 h"  # lundi seulement, partagé
    assert _hours(site).total == "20 h"  # 4 h + 8 h + 8 h


def test_a_step_finished_early_counts_no_day_after(clock, site, bureau, worker):
    """Recette du 22.12.2026 (R37-2, D-672) : terminée le lundi au lieu du mercredi, l'étape
    comptait encore le mardi et le mercredi ; budget et rentabilité étaient faux. L'autre chantier
    reçoit alors toute la journée de Tom."""
    other = make.worksite(bureau, name="Atelier Suivant")
    make.step(other, bureau, start=MONDAY, end=WEDNESDAY, team=[worker])
    assert (_hours(site).total, _hours(other).total) == ("12 h", "12 h")
    clock(at(MONDAY, 7, 37))
    step = site.steps.get()
    make.finish(step, bureau)
    clock(AFTER_WEEK)
    assert _hours(site) == registry.WorksiteHours("4 h", (("Tom Terrain", "4 h"),), minutes=4 * 60)
    assert _hours(other).total == "20 h"  # 4 h + 8 h + 8 h
    worksites.reopen_step(step, actor=bureau)  # rouverte, elle reprend ses dates
    assert (_hours(site).total, _hours(other).total) == ("12 h", "12 h")


def test_a_step_finished_late_or_before_its_start(clock, site, bureau, worker):
    """Finie après sa date : ses jours prévus, sans un de plus. Finie avant de commencer : son
    premier jour, jamais un jour d'avant."""
    clock(AFTER_WEEK)
    make.finish(site.steps.get(), bureau)
    assert _hours(site).total == "24 h"
    early = make.worksite(bureau, name="Atelier Avancé")
    clock(at(MONDAY, 9))
    make.finish(make.step(early, bureau, start=TUESDAY, end=WEDNESDAY, team=[worker]), bureau)
    clock(AFTER_WEEK)
    assert _hours(early).total == "4 h"  # mardi seulement, partagé avec la villa


def test_today_counts_the_elapsed_base_only(clock, site, worker):
    assert _hours(site, at(MONDAY, 10)).total == "2 h 30"
    assert _hours(site, at(MONDAY, 7)).total == "0 h"
    assert _hours(site, at(TUESDAY, 12, 30)).total == "12 h 30"


def test_minutes_are_the_total_shown_d337(clock, site, worker):
    """Lot F7 (D-337) : les minutes du registre sont le total écrit, arrondi de la même façon."""
    for moment, text, minutes in [
        (at(MONDAY, 7), "0 h", 0),
        (at(MONDAY, 10), "2 h 30", 150),
        (at(TUESDAY, 12, 30), "12 h 30", 750),
    ]:
        found = _hours(site, moment)
        assert (found.total, found.minutes) == (text, minutes)


def test_future_steps_and_sites_without_team_give_nothing(clock, bureau, worker):
    later = make.worksite(bureau, name="Plus tard")
    make.step(later, bureau, start=AFTER_WEEK.date() + timedelta(days=7), team=[worker])
    assert _hours(later) == registry.WorksiteHours("0 h", minutes=0)
    alone = make.worksite(bureau, name="Sans équipe")
    make.step(alone, bureau, start=MONDAY, end=WEDNESDAY)
    assert _hours(alone) == registry.WorksiteHours("0 h", minutes=0)


def test_noted_overtime_for_this_site_is_added_uncapped(clock, site, bureau, worker):
    """US7, scénario 2 : 8 h de journée et 12 h notées le même jour, 20 h pour ce lundi."""
    overtime.add(worker, actor=bureau, day=MONDAY, minutes=720, worksite=site)
    removed = overtime.add(worker, actor=bureau, day=TUESDAY, minutes=60, worksite=site)
    overtime.remove(removed.pk, actor=bureau)
    overtime.add(worker, actor=bureau, day=TUESDAY, minutes=90)  # sans chantier
    assert _hours(site).total == "36 h"  # 24 h + 12 h


def test_a_validated_week_is_read_from_its_record(clock, direction, site, bureau, worker):
    fictitious_week(worker, bureau)
    weeks.validate([worker.pk], WEEK, actor=direction, now=AFTER_WEEK)
    WorkingDay.objects.filter(weekday=0).update(afternoon_end=time(18, 30))
    assert _hours(site).total == "22 h 30"
    weeks.reopen(worker.pk, WEEK, actor=direction, now=AFTER_WEEK)
    assert _hours(site).total == "24 h 30"


def test_an_intervention_during_the_ranges_never_counts_twice(clock, site, bureau, worker):
    job = fictitious_week(worker, bureau)
    hours_entry(job, worker, MONDAY, time(9), time(10))
    hours_entry(job, worker, MONDAY, time(9, 30), time(10, 30))
    assert _hours(site).total == "21 h"  # lundi 6 h 30


def test_a_person_who_starts_later_counts_from_her_first_day(clock, site, worker):
    entered(worker, TUESDAY)
    assert _hours(site).total == "16 h"


def _created(person, day):
    """Compte créé ce jour-là, sans date d'entrée sur sa fiche."""
    person.date_joined = at(day)
    person.save(update_fields=["date_joined"])
    return entered(person, None)


def test_days_before_an_account_without_an_entry_date_are_told(clock, site, worker):
    """R37-1 : sans date d'entrée, les heures comptent dès la création du compte (voulu) ; le
    chantier dit de qui il laisse des jours de côté, avec la fiche à compléter."""
    _created(worker, TUESDAY)
    found = _hours(site)
    assert found.total == "16 h"
    [left] = found.left_out
    assert left.text == (
        "Les jours de Tom Terrain avant le 22.12.2026 ne sont pas comptés : "
        "sa date d'entrée manque."
    )
    assert left.edit_url == reverse("staff:edit", args=[worker.pk])
    entered(worker, MONDAY)
    assert _hours(site).total == "24 h" and _hours(site).left_out == ()


def test_nothing_is_told_when_no_planned_day_is_left_out(
    clock, site, bureau, worker, worker_b, make_user
):
    """Entrée notée plus tard : ses jours d'avant ne comptent pas, à raison. Compte créé avant le
    chantier : rien ne manque. Un sous-traitant n'a pas d'heures dans Fildeau."""
    entered(worker, TUESDAY)
    _created(worker_b, MONDAY)
    guest = factories.subcontractor(factories.company(bureau))
    _created(guest, WEDNESDAY)
    make.step(site, bureau, label="Finitions", start=MONDAY, end=TUESDAY, team=[worker_b, guest])
    found = _hours(site)
    assert found.left_out == ()
    assert [name for name, _text in found.people] == ["Lou Lavabo", "Tom Terrain"]


def test_each_person_is_told_once_by_name(clock, site, bureau, worker, worker_b):
    for person in (worker, worker_b):
        _created(person, WEDNESDAY)
    make.step(site, bureau, label="Finitions", start=MONDAY, end=TUESDAY, team=[worker, worker_b])
    assert [left.name for left in _hours(site).left_out] == ["Lou Lavabo", "Tom Terrain"]


def _queries(site) -> int:
    with CaptureQueriesContext(connection) as captured:
        _hours(site)
    return len(captured)


def test_a_fixed_number_of_reads(clock, site, bureau, worker, make_user):
    small = _queries(site)
    others = [entered(make_user(f"tech{n}", "technicien", is_field_worker=True)) for n in range(4)]
    for index, person in enumerate(others):
        extra = make.worksite(bureau, name=f"Chantier {index}")
        make.step(extra, bureau, start=MONDAY, end=WEDNESDAY, team=[person, worker])
        make.step(site, bureau, label=f"Étape {index}", start=MONDAY, end=CHRISTMAS, team=[person])
        overtime.add(person, actor=bureau, day=MONDAY, minutes=30, worksite=site)
    assert _queries(site) == small


# « Voir les jours » (recette R17-1, D-683) : chaque jour compté, et ce qui en est retiré --------


def _days(site, name="Tom Terrain", now=AFTER_WEEK):
    """(jour, « 6 h 30 », remarques) de chaque jour compté d'une personne."""
    [found] = [days for person, _text, days in _hours(site, now).rows if person == name]
    return [(day.day, day.text, day.notes) for day in found]


def test_each_day_is_told_with_what_an_intervention_took_out(clock, site, bureau, worker):
    """Le mardi coupé par une urgence d'1 h 30 : le chantier compte 6 h 30, et le dit."""
    fictitious_week(worker, bureau)
    assert _days(site) == [
        (MONDAY, "8 h", ()),
        (TUESDAY, "6 h 30", ("1 h 30 d'intervention retirée",)),
        (WEDNESDAY, "8 h", ()),
    ]


def test_the_days_add_up_to_the_total(clock, bureau, worker):
    """Sept chantiers le même jour (480 minutes ÷ 7) : les jours font exactement le total."""
    shared = [make.worksite(bureau, name=f"Chantier {rank}") for rank in range(7)]
    for item in shared:
        make.step(item, bureau, start=MONDAY, end=WEDNESDAY, team=[worker])
    found = _hours(shared[0])
    [(name, text, days)] = found.rows
    assert (name, text) == ("Tom Terrain", "3 h 26")  # 3 × 68,57 minutes
    assert sum(day.minutes for day in days) == 3 * 60 + 26
    assert {day.notes for day in days} == {("journée partagée entre 7 chantiers",)}


def test_a_day_spent_on_an_intervention_is_shown_with_nothing(clock, site, bureau, worker):
    job = fictitious_week(worker, bureau)
    hours_entry(job, worker, MONDAY, time(7), time(18))
    assert _days(site)[0] == (MONDAY, "0 h", ("8 h d'intervention retirée",))


def test_a_morning_step_loses_nothing_to_an_afternoon_job(clock, bureau, worker):
    """Étape « Matin » : l'intervention de l'après-midi ne retire rien au chantier."""
    morning = make.worksite(bureau, name="Atelier du matin")
    worksites.add_step(
        morning,
        actor=bureau,
        label="Percements",
        start_date=MONDAY,
        end_date=MONDAY,
        team=[worker],
        slot="matin",
    )
    job = fictitious_week(worker, bureau)
    hours_entry(job, worker, MONDAY, time(14), time(15))
    [(day, _text, notes)] = _days(morning)
    assert (day, notes) == (MONDAY, ("le matin",))


def test_noted_overtime_and_today_are_told(clock, site, bureau, worker):
    """Un jour de congé où l'on est quand même venu : ses heures en plus, seules."""
    fictitious_week(worker, bureau)
    make.step(site, bureau, label="Finitions", start=THURSDAY, end=THURSDAY, team=[worker])
    overtime.add(worker, actor=bureau, day=MONDAY, minutes=120, worksite=site)
    overtime.add(worker, actor=bureau, day=THURSDAY, minutes=60, worksite=site)
    assert _days(site) == [
        (MONDAY, "10 h", ("dont 2 h en plus",)),
        (TUESDAY, "6 h 30", ("1 h 30 d'intervention retirée",)),
        (WEDNESDAY, "8 h", ()),
        (THURSDAY, "1 h", ("dont 1 h en plus",)),
    ]
    assert _days(site, now=at(MONDAY, 10))[0] == (
        MONDAY,
        "4 h 30",
        ("dont 2 h en plus", "jusqu'à maintenant"),
    )


def test_the_week_of_a_person_reads_the_same_parts(clock, site, bureau, worker):
    """``worker_days``, pour la semaine de l'ouvrier : le même calcul que la fiche du chantier."""
    fictitious_week(worker, bureau)
    found = sites.worker_days(worker, MONDAY, CHRISTMAS, now=AFTER_WEEK)
    assert sorted(found) == [MONDAY, TUESDAY, WEDNESDAY]
    [tuesday] = found[TUESDAY]
    assert (tuesday.number, tuesday.name) == (site.number, "Villa des Heures")
    assert (tuesday.text, tuesday.minutes) == ("6 h 30", 390)
    assert tuesday.notes == ("1 h 30 d'intervention retirée",)
    assert tuesday.url == reverse("worksites:detail", args=[site.number])
