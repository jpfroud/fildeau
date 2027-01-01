"""Retirer une personne dont le chronomètre tourne (D-900).

L'heure du démarrage disparaissait sans un mot. Le bureau la voit maintenant avant d'enregistrer,
et confirme ; le chronomètre commun continue avec l'équipe qui reste. Données fictives.
"""

import html
import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions.models import Assignment, Intervention, Status
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def third(make_user):
    return make_user("technicien.c.test", role="technicien", first_name="Sami", last_name="Évier")


def _started(actor, workers, first):
    job = factories.planned(actor, workers, timezone.localdate(), "journee")
    began = timezone.now() - timedelta(days=1)
    Assignment.objects.filter(intervention=job, worker=first).update(started_at=began)
    Intervention.objects.filter(pk=job.pk).update(status=Status.EN_COURS)
    job.refresh_from_db()
    return job, began


def _plan(office, job, workers, **more):
    data = {
        "start_date": timezone.localdate().isoformat(),
        "slot": "journee",
        "workers": [worker.pk for worker in workers],
        "version": job.version,
        **more,
    }
    response = office.post(reverse("interventions:plan", args=[job.number]), data)
    return response, html.unescape(response.content.decode())


def _asked(page) -> str:
    return re.search(r'name="drop_timer" value="([^"]+)"', page)[1]


def _running(job) -> dict:
    return dict(job.assignments.values_list("worker__username", "started_at"))


def _journal(job, action) -> list[tuple]:
    rows = AuditEntry.objects.filter(object_id=str(job.pk), action=action)
    return list(rows.values_list("field", "old_value", "new_value"))


def test_the_common_timer_goes_to_who_stays(office, bureau, technicien, technicien_b):
    job, began = _started(bureau, [technicien, technicien_b], technicien)
    stamp = f"{timezone.localtime(began):%d.%m.%Y à %H:%M}"
    response, page = _plan(office, job, [technicien_b])
    assert response.status_code == 200
    assert f"{technicien.display_name} a démarré le {stamp}" in page
    assert f"continue avec {technicien_b.display_name}" in page
    assert _running(job)[technicien.username] == began  # rien n'est enregistré

    response, _ = _plan(office, job, [technicien_b], drop_timer=_asked(page))
    assert response.status_code == 302
    assert _running(job) == {technicien_b.username: began}
    written = stamp.replace(" à ", " ")
    assert _journal(job, "assignment.stop") == [(technicien.display_name, written, "")]
    assert _journal(job, "assignment.start") == [(technicien_b.display_name, "", written)]


def test_nobody_stays_the_timer_stops_and_the_journal_keeps_its_start(
    office, bureau, technicien, technicien_b
):
    job, began = _started(bureau, [technicien], technicien)
    _, page = _plan(office, job, [technicien_b])
    assert "le chronomètre s'arrête, sans heures notées" in page
    response, _ = _plan(office, job, [technicien_b], drop_timer=_asked(page))
    assert response.status_code == 302
    assert _running(job) == {technicien_b.username: None}
    written = f"{timezone.localtime(began):%d.%m.%Y %H:%M}"
    assert _journal(job, "assignment.stop") == [(technicien.display_name, written, "")]


def test_the_agreement_is_for_what_was_shown(office, bureau, technicien, technicien_b, third):
    """Accord donné quand le chronomètre passait à l'un ; il passerait maintenant à personne."""
    job, _ = _started(bureau, [technicien, technicien_b], technicien)
    _, page = _plan(office, job, [technicien_b])
    response, _ = _plan(office, job, [third], drop_timer=_asked(page))
    assert response.status_code == 200
    assert technicien.username in _running(job)


def test_without_a_running_timer_nothing_is_asked(office, bureau, technicien, technicien_b):
    job, _ = _started(bureau, [technicien, technicien_b], technicien)
    response, _ = _plan(office, job, [technicien])
    assert response.status_code == 302
    assert _running(job)[technicien.username]
