"""Chevauchements : un avertissement, jamais un blocage (FR-033, US3-4, D-032, T115).

Le matin couvre la journée jusqu'à 12 h, l'après-midi à partir de 12 h, la journée tout le
jour ; des heures qui se touchent ne se chevauchent pas. Seules comptent les autres
interventions planifiées ou en cours du même intervenant.
"""

from datetime import date, time

import pytest

from apps.interventions import planning, services
from apps.interventions.models import Intervention, Status
from apps.interventions.planning import Appointment
from tests import factories

MONDAY = date(2026, 12, 14)
TUESDAY = date(2026, 12, 15)
WEDNESDAY = date(2026, 12, 16)
FRIDAY = date(2026, 12, 18)


def _day(slot, start=None, end=None, day=MONDAY):
    return Appointment(day, day, slot, start, end)


@pytest.mark.parametrize(
    ("first", "second", "overlap"),
    [
        (_day("heure", time(8), time(10)), _day("heure", time(9), time(11)), True),
        (_day("heure", time(8), time(10)), _day("heure", time(10), time(11)), False),
        (_day("matin"), _day("heure", time(11), time(13)), True),
        (_day("matin"), _day("heure", time(12), time(13)), False),
        (_day("matin"), _day("apres_midi"), False),
        (_day("apres_midi"), _day("heure", time(11, 30), time(12, 30)), True),
        (_day("journee"), _day("apres_midi"), True),
        (_day("journee"), _day("heure", time(18), time(19)), True),
        (_day("matin"), _day("matin"), True),
        (_day("matin"), _day("matin", day=TUESDAY), False),
    ],
)
def test_same_day_overlaps(first, second, overlap):
    assert bool(planning.overlapping_days(first, second)) is overlap
    assert bool(planning.overlapping_days(second, first)) is overlap


def test_appointments_over_several_days():
    assert planning.overlapping_days(
        Appointment(MONDAY, WEDNESDAY, "matin"), Appointment(WEDNESDAY, FRIDAY, "journee")
    ) == [WEDNESDAY]
    assert (
        planning.overlapping_days(
            Appointment(MONDAY, WEDNESDAY, "matin"), Appointment(MONDAY, FRIDAY, "apres_midi")
        )
        == []
    )
    assert (
        planning.overlapping_days(
            Appointment(MONDAY, TUESDAY, "journee"), Appointment(WEDNESDAY, FRIDAY, "journee")
        )
        == []
    )


def test_no_appointment_never_overlaps():
    assert planning.overlapping_days(Appointment(), _day("journee")) == []


@pytest.mark.django_db
def test_conflicts_are_reported_but_the_planning_is_kept(bureau, technicien, technicien_b):
    first = factories.planned(bureau, [technicien], MONDAY, "matin")
    other_worker = factories.planned(bureau, [technicien_b], MONDAY, "journee")
    second = factories.intervention(bureau)
    result = services.plan_intervention(
        second,
        appointment=_day("heure", time(9), time(10)),
        workers=[technicien, technicien_b],
        version=second.version,
        actor=bureau,
    )
    found = {(c.worker, c.other, c.day) for c in result.conflicts}
    assert found == {(technicien, first, MONDAY), (technicien_b, other_worker, MONDAY)}
    second.refresh_from_db()
    assert second.status == Status.PLANIFIEE
    assert second.assignments.count() == 2


@pytest.mark.django_db
def test_conflict_message_is_plain_french(bureau, technicien):
    first = factories.planned(bureau, [technicien], MONDAY, "matin")
    second = factories.planned(bureau, [technicien], MONDAY, "journee")
    [conflict] = planning.find_conflicts(second)
    assert conflict.message() == (
        f"Attention : Tom Terrain a déjà la demande {first.number} le lundi 14.12.2026 (matin)."
    )


@pytest.mark.django_db
def test_the_intervention_itself_and_other_workers_are_ignored(bureau, technicien, technicien_b):
    planned = factories.planned(bureau, [technicien], MONDAY, "journee")
    factories.planned(bureau, [technicien_b], MONDAY, "journee")
    assert planning.find_conflicts(planned) == []


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("status", "counted"),
    [
        ("en_cours", True),
        ("a_poursuivre", False),
        ("terminee", False),
        ("annulee", False),
    ],
)
def test_only_planned_or_ongoing_interventions_count(bureau, technicien, status, counted):
    other = factories.planned(bureau, [technicien], MONDAY, "journee")
    Intervention.objects.filter(pk=other.pk).update(status=status)
    planned = factories.planned(bureau, [technicien], MONDAY, "matin")
    assert bool(planning.find_conflicts(planned)) is counted


@pytest.mark.django_db
def test_partial_planning_has_no_conflict(bureau, technicien):
    factories.planned(bureau, [technicien], MONDAY, "journee")
    partial = factories.intervention(bureau)
    result = services.plan_intervention(
        partial, appointment=Appointment(), workers=[technicien], version=1, actor=bureau
    )
    assert result.conflicts == []
    assert planning.find_conflicts(partial) == []
