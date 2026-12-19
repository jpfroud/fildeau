"""Intervenants proposés au planning (spécification 014, research.md R6, FR-016).

Une app du dessus (les entretiens périodiques) propose des intervenants par
``extensions.register_suggested_workers`` ; le formulaire « Planifier » les coche d'avance quand
la demande n'en a aucun. Sans lecteur inscrit, le planning garde ses règles d'avant.
"""

import datetime

import pytest

from apps.interventions import extensions
from apps.interventions.forms_planning import PlanForm
from tests import factories

pytestmark = pytest.mark.django_db


def _proposing(*workers):
    def reader(intervention):
        return list(workers)

    return reader


def _initial_workers(intervention) -> list:
    intervention.refresh_from_db()
    return list(PlanForm(intervention=intervention).initial["workers"])


def test_without_reader_nothing_is_proposed(bureau, technicien):
    job = factories.intervention(bureau)
    with extensions.use():
        assert extensions.suggested_workers(job) == []
        assert _initial_workers(job) == []


def test_proposed_workers_are_ticked_when_none_is_assigned(bureau, technicien, technicien_b):
    job = factories.intervention(bureau)
    with extensions.use(workers=[_proposing(technicien, technicien_b, technicien)]):
        assert [worker.pk for worker in extensions.suggested_workers(job)] == [
            technicien.pk,
            technicien_b.pk,
        ]
        assert sorted(_initial_workers(job)) == sorted([technicien.pk, technicien_b.pk])


def test_an_assigned_request_keeps_its_workers(bureau, technicien, technicien_b):
    job = factories.planned(bureau, [technicien], datetime.date(2027, 3, 1))
    with extensions.use(workers=[_proposing(technicien_b)]):
        assert _initial_workers(job) == [technicien.pk]


def test_inactive_and_office_accounts_are_never_proposed(bureau, technicien, make_user):
    job = factories.intervention(bureau)
    gone = make_user("noe.nouveau", role="technicien", is_active=False)
    with extensions.use(workers=[_proposing(gone, bureau, technicien)]):
        assert _initial_workers(job) == [technicien.pk]
