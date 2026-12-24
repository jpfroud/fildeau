"""Notifications des changements du planning (spec 004, T007 ; FR-009 à FR-013, D-214).

L'auditeur est appelé dans la transaction de chaque enregistrement du planning : affectation,
retrait, déplacement, annulation, réouverture. Comptes et données fictifs.
"""

from datetime import date, time, timedelta

import pytest
from django.utils import timezone

from apps.interventions import billing, extensions, services
from apps.interventions.appointments import Appointment, AppointmentSlot
from apps.interventions.models import Status
from apps.notifications import planning
from apps.notifications import services as alerts
from apps.notifications.models import Kind, Notification
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 21)


def _texts(user) -> list[str]:
    notes = Notification.objects.filter(recipient=user).order_by("pk")
    return list(notes.values_list("text", flat=True))


def _kinds(user) -> list[str]:
    notes = Notification.objects.filter(recipient=user).order_by("pk")
    return list(notes.values_list("kind", flat=True))


def _plan(job, workers, day, actor, slot="matin", **times):
    return factories.planned(actor, workers, day, slot, intervention_=job, **times)


def _apply(job, action, actor, **extra):
    job.refresh_from_db()
    return billing.apply(job, action, actor=actor, version=job.version, **extra)


def test_assigned_workers_get_the_appointment(bureau, technicien, technicien_b, open_request):
    job = _plan(open_request, [technicien, technicien_b], MONDAY, bureau)
    expected = f"Nouvelle intervention n° {job.number} : lundi 21.12, le matin"
    assert _texts(technicien) == [expected]
    assert _texts(technicien_b) == [expected]
    assert _texts(bureau) == []


def test_removed_moved_and_added_each_get_one_message(
    bureau, technicien, technicien_b, make_user, open_request
):
    third = make_user("technicien.c.test", role="technicien", first_name="Max", last_name="Prêt")
    job = _plan(open_request, [technicien, technicien_b], MONDAY, bureau)
    Notification.objects.all().delete()
    _plan(job, [technicien, third], MONDAY + timedelta(days=1), bureau, "apres_midi")
    assert _texts(technicien_b) == [
        f"Retiré de l'intervention n° {job.number} : lundi 21.12, le matin"
    ]
    assert _texts(technicien) == [
        f"Intervention n° {job.number} déplacée : mardi 22.12, l'après-midi"
    ]
    assert _texts(third) == [f"Nouvelle intervention n° {job.number} : mardi 22.12, l'après-midi"]


def test_hours_moved_the_same_day_count_as_a_move(bureau, technicien, open_request):
    start, end = time(8), time(10)
    job = _plan(open_request, [technicien], MONDAY, bureau, "heure", start_time=start, end_time=end)
    _plan(job, [technicien], MONDAY, bureau, "heure", start_time=time(9), end_time=end)
    assert _kinds(technicien) == [Kind.ASSIGNED, Kind.MOVED]
    assert _texts(technicien)[-1].endswith("de 09:00 à 10:00")


def test_nothing_for_a_change_outside_the_planning(bureau, technicien, open_request):
    job = _plan(open_request, [technicien], MONDAY, bureau)
    job.refresh_from_db()
    services.set_work_order_ref(job, "BT-FICTIF-1", actor=bureau)
    _plan(job, [technicien], MONDAY, bureau)  # même rendez-vous : rien n'est enregistré
    assert _kinds(technicien) == [Kind.ASSIGNED]


def test_back_to_be_planned_tells_who_is_removed(bureau, technicien, open_request):
    job = _plan(open_request, [technicien], MONDAY, bureau)
    job.refresh_from_db()
    services.plan_intervention(
        job, appointment=Appointment(), workers=[], version=job.version, actor=bureau
    )
    assert _kinds(technicien) == [Kind.ASSIGNED, Kind.REMOVED]


def test_cancel_and_reactivate(bureau, technicien, open_request):
    """Constat R27-4 (D-623) : réactivée, elle revient « À planifier », dans la journée de
    personne : aucune alerte. De nouveau planifiée, même personne et même heure : « Nouvelle
    intervention », comme une affectation."""
    job = _plan(open_request, [technicien], MONDAY, bureau)
    _apply(job, billing.CANCEL, bureau, reason="Le locataire a réparé lui-même")
    _apply(job, billing.REACTIVATE, bureau)
    cancelled = f"Intervention n° {job.number} annulée : lundi 21.12, le matin"
    assert _texts(technicien)[1:] == [cancelled]
    _plan(job, [technicien], MONDAY, bureau)
    assert _texts(technicien)[1:] == [
        cancelled,
        f"Nouvelle intervention n° {job.number} : lundi 21.12, le matin",
    ]
    # Le motif d'annulation n'est jamais dans une notification (FR-027).
    assert not Notification.objects.filter(text__contains="locataire").exists()


def test_the_bell_keeps_what_the_worker_knew(bureau, technicien, technicien_b, open_request):
    """Constat R27-3 (D-625) : retiré ou annulé, l'ouvrier lit encore l'objet, le jour, le
    moment et la rue qu'il connaissait à l'envoi, sans lien ; jamais ce qui change ensuite."""
    job = _plan(open_request, [technicien], MONDAY, bureau)
    street = job.location.building.street_line
    _plan(job, [technicien_b], MONDAY, bureau)
    type(job).objects.filter(pk=job.pk).update(subject="Objet changé ensuite")
    _apply(job, billing.CANCEL, bureau, reason="Le locataire a réparé lui-même")

    def lines(user):
        notes = Notification.objects.filter(recipient=user).order_by("pk")
        return [
            (row.title, row.notification.text, row.place, row.url)
            for row in alerts.rows(user, notes)
        ]

    assert lines(technicien) == [
        (
            "Fuite sous l'évier",
            f"Nouvelle intervention n° {job.number} : lundi 21.12, le matin",
            street,
            "",
        ),
        (
            "Fuite sous l'évier",
            f"Retiré de l'intervention n° {job.number} : lundi 21.12, le matin",
            street,
            "",
        ),
    ]
    assert lines(technicien_b)[-1] == (
        "Objet changé ensuite",
        f"Intervention n° {job.number} annulée : lundi 21.12, le matin",
        street,
        "",
    )


def test_complete_says_nothing_and_reopen_tells_the_worker(bureau, technicien, open_request):
    job = _plan(open_request, [technicien], MONDAY, bureau)
    _apply(job, billing.COMPLETE, bureau)
    assert _kinds(technicien) == [Kind.ASSIGNED]
    _apply(job, billing.REOPEN, bureau)
    assert _kinds(technicien) == [Kind.ASSIGNED, Kind.REOPENED]


def test_billing_says_nothing_to_the_worker(bureau, technicien, open_request):
    """« Facturée », « Non facturable » et « Remettre à facturer » : l'intervenant voit toujours
    « Terminée » et jamais la facturation (D-031) ; ni « rouverte », ni autre chose."""
    job = _plan(open_request, [technicien], MONDAY, bureau)
    _apply(job, billing.COMPLETE, bureau)
    _apply(job, billing.INVOICE, bureau, reference="FA-1001")
    _apply(job, billing.BACK_TO_COMPLETED, bureau)
    _apply(job, billing.NOT_BILLABLE, bureau, reason="Garantie du chauffe-eau")
    _apply(job, billing.BACK_TO_COMPLETED, bureau)
    assert _kinds(technicien) == [Kind.ASSIGNED]


def test_the_author_is_never_notified(make_user, technicien, open_request):
    boss = make_user("bureau.terrain", first_name="Noé", last_name="Robinet", is_field_worker=True)
    _plan(open_request, [boss, technicien], MONDAY, boss)
    assert _kinds(boss) == []
    assert _kinds(technicien) == [Kind.ASSIGNED]


def _snapshot(status, day=MONDAY, workers=(1, 2)):
    appointment = Appointment(day, day, AppointmentSlot.MATIN) if day else Appointment()
    return extensions.PlanningSnapshot(status, appointment, frozenset(workers))


def test_the_strongest_change_wins_for_each_worker():
    before = _snapshot(Status.PLANIFIEE, workers=(1, 2))
    after = _snapshot(Status.ANNULEE, MONDAY + timedelta(days=1), workers=(2, 3))
    found = planning.changes(before, after)
    # D-625 (constat R27-3) : le retrait et l'annulation disent le rendez-vous qu'il connaissait.
    was = " : lundi 21.12, le matin"
    assert found[1] == (Kind.REMOVED, was)
    assert found[2] == (Kind.CANCELLED, was)
    assert found[3][0] == Kind.ASSIGNED


def test_an_urgent_cause_only_tells_who_is_removed():
    before = _snapshot(Status.A_PLANIFIER, None, workers=(1,))
    after = _snapshot(Status.PLANIFIEE, MONDAY, workers=(2,))
    assert planning.changes(before, after, extensions.URGENT) == {1: (Kind.REMOVED, "")}


def test_work_already_done_tells_nobody():
    """Spéc. 023, D-461 : un travail déjà fait, noté après coup, ne prévient personne."""
    before = _snapshot(Status.A_PLANIFIER, None, workers=())
    after = _snapshot(Status.PLANIFIEE, MONDAY, workers=(1, 2))
    assert planning.changes(before, after, extensions.ALREADY_DONE) == {}


def test_back_in_the_day_of_its_workers_is_a_new_intervention():
    """Constat R27-4 (D-623) : « À planifier » n'est dans la journée de personne ; planifiée,
    chacun de ses intervenants reçoit « Nouvelle intervention », même s'il y était déjà."""
    assert planning.changes(_snapshot(Status.ANNULEE), _snapshot(Status.A_PLANIFIER)) == {}
    found = planning.changes(_snapshot(Status.A_PLANIFIER), _snapshot(Status.PLANIFIEE))
    assert found == dict.fromkeys((1, 2), (Kind.ASSIGNED, " : lundi 21.12, le matin"))


def test_a_new_place_alone_is_a_move():
    """Constat R27-2 (D-622) : le lieu seul changé se dit « déplacée », avec le nouveau lieu."""
    before = extensions.PlanningSnapshot(
        Status.PLANIFIEE, Appointment(MONDAY, MONDAY, AppointmentSlot.MATIN), frozenset({1}), "A"
    )
    after = extensions.PlanningSnapshot(before.status, before.appointment, before.workers, "B")
    assert planning.changes(before, after) == {1: (Kind.MOVED, " : nouveau lieu, B")}


def test_reopened_and_moved_together():
    before = _snapshot(Status.TERMINEE, workers=(1,))
    after = _snapshot(Status.EN_COURS, MONDAY + timedelta(days=7), workers=(1,))
    kind, facts = planning.changes(before, after)[1]
    assert kind == Kind.REOPENED
    assert facts == " et déplacée : lundi 28.12, le matin"


def test_a_listener_error_cancels_the_planning(bureau, technicien, open_request):
    def broken(*args):
        raise RuntimeError("panne")

    with extensions.use(listeners=[broken]), pytest.raises(RuntimeError):
        _plan(open_request, [technicien], timezone.localdate(), bureau)
    open_request.refresh_from_db()
    assert open_request.status == Status.A_PLANIFIER
    assert not open_request.assignments.exists()
