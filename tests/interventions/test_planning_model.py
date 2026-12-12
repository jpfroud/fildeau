"""Rendez-vous et affectations : règles garanties par la base (FR-031, D-032, T113).

Les contraintes sont vérifiées par des mises à jour directes en base, sans passer par le
service : une donnée incohérente ne peut pas exister, même écrite par erreur.
"""

from datetime import date, time

import pytest
from django.db import IntegrityError, transaction

from apps.interventions.models import AppointmentSlot, Assignment, Intervention, Status
from apps.interventions.planning import Appointment
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
WEDNESDAY = date(2026, 12, 16)


def _set(intervention, **fields):
    Intervention.objects.filter(pk=intervention.pk).update(**fields)


def test_a_new_request_has_no_appointment(bureau):
    request_ = factories.intervention(bureau)
    assert request_.appointment_start_date is None
    assert request_.appointment_end_date is None
    assert request_.appointment_slot == ""
    assert (request_.start_time, request_.end_time) == (None, None)
    assert request_.status == Status.A_PLANIFIER


def test_slots_are_the_expected_ones():
    assert AppointmentSlot.values == ["matin", "apres_midi", "journee", "heure"]


def test_one_assignment_per_worker_and_intervention(bureau, technicien):
    request_ = factories.intervention(bureau)
    Assignment.objects.create(intervention=request_, worker=technicien, assigned_by=bureau)
    with pytest.raises(IntegrityError), transaction.atomic():
        Assignment.objects.create(intervention=request_, worker=technicien, assigned_by=bureau)


def _day(**extra):
    return {"appointment_start_date": MONDAY, "appointment_end_date": MONDAY, **extra}


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"appointment_end_date": MONDAY}, id="fin-sans-debut"),
        pytest.param({"appointment_slot": "matin"}, id="creneau-sans-date"),
        pytest.param({"start_time": time(8), "end_time": time(10)}, id="heures-sans-date"),
        pytest.param({"appointment_start_date": MONDAY}, id="date-sans-fin"),
        pytest.param(_day(), id="date-sans-creneau"),
        pytest.param(
            _day(appointment_end_date=date(2026, 12, 13), appointment_slot="matin"),
            id="fin-avant-debut",
        ),
        pytest.param(_day(appointment_slot="heure"), id="heure-sans-heures"),
        pytest.param(
            _day(appointment_slot="heure", start_time=time(10), end_time=time(10)),
            id="duree-nulle",
        ),
        pytest.param(
            _day(appointment_slot="heure", start_time=time(11), end_time=time(10)),
            id="fin-avant-debut-heures",
        ),
        pytest.param(
            _day(appointment_slot="matin", start_time=time(8), end_time=time(10)),
            id="heures-hors-creneau-heure",
        ),
        pytest.param(_day(appointment_slot="soir"), id="creneau-inconnu"),
        pytest.param({"status": "planifiee"}, id="planifiee-sans-date"),
    ],
)
def test_inconsistent_appointments_are_refused_by_the_database(bureau, fields):
    request_ = factories.intervention(bureau)
    with pytest.raises(IntegrityError), transaction.atomic():
        _set(request_, **fields)


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param(_day(appointment_slot="matin"), id="matin"),
        pytest.param(
            _day(appointment_end_date=WEDNESDAY, appointment_slot="journee"), id="plusieurs-jours"
        ),
        pytest.param(
            _day(appointment_slot="heure", start_time=time(8), end_time=time(10, 30)), id="heures"
        ),
        pytest.param(_day(appointment_slot="apres_midi", status="planifiee"), id="planifiee"),
    ],
)
def test_consistent_appointments_are_accepted(bureau, fields):
    request_ = factories.intervention(bureau)
    _set(request_, **fields)
    request_.refresh_from_db()
    assert request_.appointment_start_date == MONDAY


@pytest.mark.parametrize(
    ("appointment", "label"),
    [
        (Appointment(MONDAY, MONDAY, "matin"), "lundi 14.12.2026, le matin"),
        (Appointment(MONDAY, MONDAY, "apres_midi"), "lundi 14.12.2026, l'après-midi"),
        (Appointment(MONDAY, MONDAY, "journee"), "lundi 14.12.2026, toute la journée"),
        (
            Appointment(MONDAY, MONDAY, "heure", time(8), time(10, 30)),
            "lundi 14.12.2026, de 08:00 à 10:30",
        ),
        (
            Appointment(MONDAY, WEDNESDAY, "journee"),
            "du lundi 14.12.2026 au mercredi 16.12.2026, toute la journée chaque jour",
        ),
        (
            Appointment(MONDAY, WEDNESDAY, "heure", time(7, 30), time(12)),
            "du lundi 14.12.2026 au mercredi 16.12.2026, de 07:30 à 12:00 chaque jour",
        ),
        (Appointment(), ""),
    ],
)
def test_readable_appointment(appointment, label):
    assert appointment.label() == label


def test_short_form_and_assignment_text(bureau, technicien):
    assert Appointment().when() == ""
    assert Appointment(MONDAY, MONDAY, "journee").when() == "journée"
    request_ = factories.intervention(bureau)
    assignment = Assignment.objects.create(
        intervention=request_, worker=technicien, assigned_by=bureau
    )
    assert str(assignment) == f"{request_.number} : technicien.test"


def test_appointment_of_an_intervention(bureau):
    request_ = factories.intervention(bureau)
    assert Appointment.of(request_) == Appointment()
    _set(request_, **_day(appointment_slot="heure", start_time=time(8), end_time=time(9)))
    request_.refresh_from_db()
    assert Appointment.of(request_) == Appointment(MONDAY, MONDAY, "heure", time(8), time(9))
