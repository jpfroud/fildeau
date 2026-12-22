"""Intervention en une fois (spéc. 023) : cœur, service, formulaires, vues, droits et jeton.

Comptes et données fictifs (factories). Les auditeurs du planning sont remplacés par
``extensions.use`` quand un essai doit voir la cause transmise.
"""

from datetime import date

import pytest

from apps.interventions import extensions, services
from apps.interventions.appointments import Appointment, AppointmentSlot
from apps.interventions.models import Status
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 21)


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, intervention, before, after, actor, cause=""):
        self.calls.append((intervention.pk, before, after, actor, cause))


# Cœur : la cause passe de « Planifier » aux auditeurs (tranche 1, T005) ----------------------


def test_the_cause_reaches_the_planning_listeners(bureau, technicien):
    job = factories.intervention(bureau)
    recorder = Recorder()
    with extensions.use(listeners=[recorder]):
        services.plan_intervention(
            job,
            appointment=Appointment(MONDAY, MONDAY, AppointmentSlot.MATIN),
            workers=[technicien],
            version=job.version,
            actor=bureau,
            cause=extensions.ALREADY_DONE,
        )
    (_, before, after, actor, cause) = recorder.calls[0]
    assert (before.status, after.status) == (Status.A_PLANIFIER, Status.PLANIFIEE)
    assert (actor, cause) == (bureau, extensions.ALREADY_DONE)


def test_without_a_cause_planning_is_unchanged(bureau, technicien):
    job = factories.intervention(bureau)
    recorder = Recorder()
    with extensions.use(listeners=[recorder]):
        services.plan_intervention(
            job,
            appointment=Appointment(MONDAY, MONDAY, AppointmentSlot.MATIN),
            workers=[technicien],
            version=job.version,
            actor=bureau,
        )
    assert recorder.calls[0][4] == ""
