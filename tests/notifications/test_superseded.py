"""Sur un même travail, la dernière alerte fait foi (spec 004, FR-003 ; constat R60-6).

Une intervention déplacée laissait l'ancienne date en gras dans la cloche de l'ouvrier : on pouvait
se présenter le mauvais jour. Les précédentes passent en « lue », rien ne s'efface, et une alerte
d'un autre travail ou d'une autre personne ne bouge pas. Comptes et données fictifs.
"""

from datetime import date, time, timedelta

import pytest
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.interventions import billing, meetings
from apps.notifications import services, urgent
from apps.notifications.models import Kind, Notification
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 21)


def _bell(user) -> list[tuple[str, bool]]:
    """La cloche d'une personne, dans l'ordre d'arrivée : (sorte, encore en gras)."""
    notes = Notification.objects.filter(recipient=user).order_by("pk")
    return [(note.kind, not note.is_read) for note in notes]


def _plan(job, workers, day, actor, slot="matin"):
    return factories.planned(actor, workers, day, slot, intervention_=job)


def test_a_moved_intervention_leaves_only_its_new_date_in_bold(
    login_client, bureau, technicien, request_for
):
    job = _plan(request_for(subject="Robinet qui fuit"), [technicien], MONDAY, bureau)
    other = _plan(request_for(subject="Chauffe-eau froid"), [technicien], MONDAY, bureau)
    _plan(job, [technicien], MONDAY + timedelta(days=1), bureau, "apres_midi")
    _plan(job, [technicien], MONDAY + timedelta(days=2), bureau)
    assert _bell(technicien) == [
        (Kind.ASSIGNED, False),  # lundi : dépassée
        (Kind.ASSIGNED, True),  # l'autre travail : rien n'a changé pour lui
        (Kind.MOVED, False),  # mardi : dépassée
        (Kind.MOVED, True),  # mercredi : la bonne date
    ]
    client = login_client(technicien)
    page = client.get(reverse("notifications:list")).content.decode()
    assert page.count(job.number) == 3 and other.number in page  # rien ne s'efface
    assert client.get(reverse("notifications:bell")).json()["unread"] == 2


def test_cancelled_removed_or_reopened_replaces_what_came_before(
    bureau, technicien, technicien_b, open_request
):
    job = _plan(open_request, [technicien, technicien_b], MONDAY, bureau)
    _plan(job, [technicien], MONDAY, bureau)
    assert _bell(technicien_b) == [(Kind.ASSIGNED, False), (Kind.REMOVED, True)]
    # Rien n'a changé pour celui qui reste : son alerte ne bouge pas.
    assert _bell(technicien) == [(Kind.ASSIGNED, True)]
    job.refresh_from_db()
    billing.apply(job, billing.CANCEL, actor=bureau, version=job.version, reason="Travail annulé")
    assert _bell(technicien) == [(Kind.ASSIGNED, False), (Kind.CANCELLED, True)]
    assert _bell(technicien_b) == [(Kind.ASSIGNED, False), (Kind.REMOVED, True)]


def test_an_urgent_job_replaces_its_old_appointment(bureau, technicien, open_request):
    """« Envoyer en urgence » remplace le rendez-vous : l'ancienne date n'est plus en gras ; un
    renvoi ne laisse qu'une ligne en gras."""
    job = _plan(open_request, [technicien], MONDAY, bureau)
    job.refresh_from_db()
    sent = urgent.send_designated(
        job,
        worker=technicien,
        start=time(9, 7),
        duration=60,
        message="",
        version=job.version,
        actor=bureau,
    )
    assert _bell(technicien) == [(Kind.ASSIGNED, False), (Kind.URGENT, True)]
    urgent.resend(sent.dispatch.pk, actor=bureau)
    assert _bell(technicien) == [(Kind.ASSIGNED, False), (Kind.URGENT, False), (Kind.URGENT, True)]


def test_office_alerts_are_left_alone(bureau, technicien, open_request):
    """Au bureau, une urgence refusée ou sans réponse reste en gras : elle attend un geste, même
    chez une personne du bureau qui intervient aussi."""
    bureau.is_field_worker = True
    bureau.save(update_fields=["is_field_worker"])
    for kind in (Kind.URGENT_DECLINED, Kind.ASSIGNED, Kind.MOVED, Kind.URGENT_UNANSWERED):
        services.notify([bureau], kind, actor=technicien, intervention=open_request)
    assert _bell(bureau) == [
        (Kind.URGENT_DECLINED, True),
        (Kind.ASSIGNED, False),
        (Kind.MOVED, True),
        (Kind.URGENT_UNANSWERED, True),
    ]


def test_a_moved_meeting_replaces_its_old_day_only(bureau, technicien, technicien_b):
    people, day = [technicien, technicien_b], timezone.localdate() + timedelta(days=7)
    values = {
        "title": "Visite fictive",
        "kind": "seance",
        "start_date": day,
        "end_date": None,
        "slot": "matin",
        "start_time": None,
        "end_time": None,
        "place": "Chemin Fictif 4",
        "note": "",
    }
    first = meetings.create_meeting(actor=bureau, people=people, **values).meeting
    meetings.create_meeting(actor=bureau, people=people, **values | {"title": "Autre visite"})
    values["start_date"] = day + timedelta(days=1)
    meetings.update_meeting(first.pk, actor=bureau, version=1, people=people, **values)
    for person in people:
        assert _bell(person) == [
            (Kind.MEETING_ADDED, False),
            (Kind.MEETING_ADDED, True),
            (Kind.MEETING_MOVED, True),
        ]


def test_a_cancelled_worksite_replaces_its_steps_but_a_step_never_another(bureau, technicien):
    """Deux étapes d'un chantier : le message de l'une laisse celui de l'autre en gras ; le
    chantier annulé, lui, les dépasse tous, et ceux d'un autre chantier ne bougent pas."""
    site, other = make.worksite(bureau), make.worksite(bureau, name="Autre chantier")
    for kind, worksite in (
        (Kind.CREW_ADDED, site),
        (Kind.CREW_ADDED, other),
        (Kind.CREW_MOVED, site),
    ):
        services.notify([technicien], kind, actor=bureau, worksite=worksite, facts="étape 1")
    assert [bold for _kind, bold in _bell(technicien)] == [True, True, True]
    services.notify(
        [technicien], Kind.SITE_CANCELLED, actor=bureau, worksite=site, facts="étapes 1 et 2"
    )
    assert [bold for _kind, bold in _bell(technicien)] == [False, True, False, True]


def test_nothing_is_read_when_the_change_is_not_saved(bureau, technicien, open_request):
    """Même transaction : un enregistrement défait laisse l'ancienne alerte en gras."""
    services.notify([technicien], Kind.ASSIGNED, actor=bureau, intervention=open_request)

    class Undone(Exception):
        pass

    with pytest.raises(Undone), transaction.atomic():
        services.notify([technicien], Kind.MOVED, actor=bureau, intervention=open_request)
        raise Undone
    assert _bell(technicien) == [(Kind.ASSIGNED, True)]
