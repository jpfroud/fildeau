"""Pages qui montrent les urgences : un nombre de requêtes fixe (spec 004, T023 ; plan, T10).

Les états des urgences se lisent en une fois par page (``urgent.states``), les urgences qui
attendent une réponse aussi : une page avec une urgence et la même avec une douzaine lisent la
base autant de fois. Même méthode que ``tests/interventions/test_agenda.py``.
"""

from datetime import time

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.interventions.models import Priority
from apps.notifications import urgent
from tests import factories

OFFICE = ("home", "planning:week", "planning:day", "planning:month")
FIELD = ("home", "field:planning")


def _queries(client, name: str) -> int:
    client.get(reverse(name))  # première visite : couleurs et réglages lus une fois
    with CaptureQueriesContext(connection) as captured:
        response = client.get(reverse(name))
    assert response.status_code == 200
    return len(captured)


def _job(bureau, index: int):
    job = factories.intervention(bureau, priority=Priority.URGENT, subject=f"Fuite {index}")
    job.refresh_from_db()
    return job


def _send(bureau, worker, indexes) -> None:
    for index in indexes:
        job = _job(bureau, index)
        urgent.send_designated(
            job,
            worker=worker,
            start=time(7, 0),
            duration=30,
            message="",
            version=job.version,
            actor=bureau,
        )


def _propose(bureau, indexes) -> None:
    for index in indexes:
        job = _job(bureau, index)
        urgent.propose_to_team(job, duration=60, message="", version=job.version, actor=bureau)


def test_office_pages_read_a_fixed_number_of_times(login_client, bureau, technicien, technicien_b):
    office = login_client(bureau)
    _send(bureau, technicien, range(1))
    _propose(bureau, range(1, 2))
    small = [_queries(office, name) for name in OFFICE]
    _send(bureau, technicien, range(2, 8))
    _send(bureau, technicien_b, range(8, 12))
    _propose(bureau, range(12, 15))
    assert [_queries(office, name) for name in OFFICE] == small


def test_field_pages_read_a_fixed_number_of_times(login_client, bureau, technicien, technicien_b):
    field = login_client(technicien)
    _send(bureau, technicien, range(1))
    _propose(bureau, range(1, 2))
    small = [_queries(field, name) for name in FIELD]
    _send(bureau, technicien, range(2, 8))
    _send(bureau, technicien_b, range(8, 10))  # pas les siennes : ni montrées ni lues
    _propose(bureau, range(10, 14))
    assert [_queries(field, name) for name in FIELD] == small
