"""Envois d'urgence (spec 004, T012 à T016 ; FR-014 à FR-025, SC-002, SC-003 ; D-212, D-217).

Comptes et données fictifs. Les moments de l'alerte sont passés en argument (``now``) : aucune
pause dans les tests.
"""

import threading
import uuid
from datetime import date, time, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions import absences, fieldwork
from apps.interventions.appointments import Appointment, AppointmentSlot, long_date
from apps.interventions.extensions import UrgentState
from apps.interventions.models import AbsenceReason, Priority, Status
from apps.interventions.services import NotPlannableError, StaleVersionError
from apps.notifications import boxes, services, urgent
from apps.notifications.models import (
    OPEN_STATES,
    Device,
    Kind,
    Mode,
    Notification,
    State,
    UrgentDispatch,
)
from tests import factories, field_ends
from tests.notifications.conftest import at

pytestmark = pytest.mark.django_db


def _fresh(intervention):
    intervention.refresh_from_db()
    return intervention


def _send(intervention, worker, actor, *, start=time(9, 7), duration=60, message="Fuite au 2e"):
    _fresh(intervention)
    return urgent.send_designated(
        intervention,
        worker=worker,
        start=start,
        duration=duration,
        message=message,
        version=intervention.version,
        actor=actor,
    )


def _propose(intervention, actor, *, duration=60, message=""):
    _fresh(intervention)
    return urgent.propose_to_team(
        intervention, duration=duration, message=message, version=intervention.version, actor=actor
    )


def _kinds(user) -> list[str]:
    notes = Notification.objects.filter(recipient=user).order_by("pk")
    return list(notes.values_list("kind", flat=True))


def _workers(intervention) -> list[int]:
    return list(_fresh(intervention).assignments.values_list("worker_id", flat=True))


def _journal(intervention):
    return AuditEntry.objects.filter(object_type="intervention", object_id=intervention.pk)


def _together(actions) -> list:
    """Chaque action dans son fil, toutes lâchées en même temps ; rend leurs résultats."""
    barrier = threading.Barrier(len(actions))
    results, errors = [None] * len(actions), []

    def run(index, action):
        try:
            barrier.wait(timeout=10)
            results[index] = action()
        except Exception as error:  # remonté par l'assertion ci-dessous
            errors.append(error)
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=pair) for pair in enumerate(actions)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert errors == []
    return results


def _or_refusal(action):
    """L'action, ou le refus qu'une vue montre en message (état ou version changés)."""

    def run():
        try:
            return action()
        except (ValidationError, StaleVersionError) as refusal:
            return refusal

    return run


# Rendez-vous de l'urgence (FR-015, D-217) ------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "duration", "first", "last"),
    [
        (time(9, 7), 60, time(9, 5), time(10, 5)),
        (time(9, 0), 30, time(9, 0), time(9, 30)),
        (time(23, 0), 480, time(23, 0), time(23, 55)),
        (time(23, 54), 30, time(23, 50), time(23, 55)),
    ],
)
def test_appointment_is_today_rounded_down_and_ends_before_midnight(start, duration, first, last):
    day = date(2026, 12, 18)
    found = urgent.urgent_appointment(day, start, duration)
    assert found == Appointment(day, day, AppointmentSlot.HEURE, first, last)
    found.validate()


# Envoi à un intervenant (FR-016) ------------------------------------------------------------------


def test_designated_send_plans_today_with_that_worker_only(
    bureau, technicien, technicien_b, open_request
):
    later = timezone.localdate() + timedelta(days=2)
    factories.planned(bureau, [technicien_b], later, intervention_=open_request)
    Notification.objects.all().delete()
    dispatch = _send(open_request, technicien, bureau).dispatch
    job = _fresh(open_request)
    today = timezone.localdate()
    assert (job.priority, job.status) == (Priority.URGENT, Status.PLANIFIEE)
    assert job.appointment == Appointment(
        today, today, AppointmentSlot.HEURE, time(9, 5), time(10, 5)
    )
    assert _workers(job) == [technicien.pk]
    assert (dispatch.mode, dispatch.state, dispatch.worker) == (
        Mode.DESIGNATED,
        State.SENT,
        technicien,
    )
    assert list(dispatch.recipients.all()) == [technicien]
    assert dispatch.message == "Fuite au 2e"
    assert dispatch.alert_due_at == dispatch.sent_at + timedelta(minutes=10)
    texts = list(Notification.objects.filter(recipient=technicien).values_list("text", flat=True))
    # Le jour écrit, jamais « aujourd'hui » (constat R19-3).
    assert texts == [f"Urgence n° {job.number} : {long_date(today, False)}, 09:05"]
    # L'intervenant remplacé apprend son retrait ; pas d'« Affectation » pour l'urgence.
    assert _kinds(technicien_b) == [Kind.REMOVED]
    assert _kinds(bureau) == []
    assert (
        _journal(job)
        .filter(action="urgence.send", new_value="à Tom Terrain, aujourd'hui à 09:05")
        .exists()
    )
    assert not _journal(job).filter(new_value__contains="Fuite au 2e").exists()


def test_sending_to_oneself_is_acknowledged_without_notification(make_user, open_request):
    boss = make_user("bureau.terrain", first_name="Noé", last_name="Robinet", is_field_worker=True)
    dispatch = _send(open_request, boss, boss).dispatch
    assert dispatch.state == State.ACKNOWLEDGED
    assert dispatch.answered_at is not None
    assert not Notification.objects.exists()


def test_designated_send_refusals_change_nothing(bureau, technicien, direction, open_request):
    with pytest.raises(ValidationError, match="ne peut pas recevoir"):
        _send(open_request, direction, bureau)
    with pytest.raises(ValidationError, match="durée"):
        _send(open_request, technicien, bureau, duration=45)
    with pytest.raises(PermissionDenied):
        _send(open_request, technicien, technicien)
    with pytest.raises(StaleVersionError):
        urgent.send_designated(
            open_request,
            worker=technicien,
            start=time(9),
            duration=60,
            message="",
            version=open_request.version + 1,
            actor=bureau,
        )
    factories.force_status(open_request, Status.EN_COURS)
    with pytest.raises(NotPlannableError):
        _send(open_request, technicien, bureau)
    assert not UrgentDispatch.objects.exists()
    assert _fresh(open_request).priority == Priority.NORMAL
    assert not Notification.objects.exists()


def test_a_new_send_replaces_the_open_one(bureau, technicien, technicien_b, open_request):
    first = _send(open_request, technicien, bureau).dispatch
    second = _send(open_request, technicien_b, bureau).dispatch
    first.refresh_from_db()
    assert (first.state, first.closed_by) == (State.REPLACED, bureau)
    assert second.state == State.SENT
    assert UrgentDispatch.objects.filter(state__in=OPEN_STATES).count() == 1
    assert _kinds(technicien) == [Kind.URGENT, Kind.REMOVED]


# Proposition à l'équipe et prise (FR-017, FR-018, SC-002) -----------------------------------------


def test_team_proposal_reaches_available_workers_only(
    bureau, technicien, technicien_b, make_user, open_request
):
    away = make_user("technicien.c.test", role="technicien", first_name="Max", last_name="Absent")
    office_worker = make_user("bureau.terrain", is_field_worker=True)
    make_user("ancien.test", role="technicien", is_active=False)
    today = timezone.localdate()
    absences.add_absence(
        worker=away,
        start_date=today,
        end_date=today,
        period="journee",
        reason=AbsenceReason.CONGE,
        actor=bureau,
    )
    dispatch = _propose(open_request, bureau, message="Inondation")
    job = _fresh(open_request)
    assert (job.status, job.priority) == (Status.A_PLANIFIER, Priority.URGENT)
    assert _workers(job) == []
    assert dispatch.state == State.PROPOSED
    assert set(dispatch.recipients.all()) == {technicien, technicien_b, office_worker}
    for person in (technicien, technicien_b, office_worker):
        assert _kinds(person) == [Kind.URGENT_OFFER]
    assert _kinds(away) == []
    assert _journal(job).filter(action="urgence.propose", new_value="à 3 intervenants").exists()


def test_a_morning_absence_counts_until_noon(bureau, technicien):
    today = timezone.localdate()
    absences.add_absence(
        worker=technicien,
        start_date=today,
        end_date=today,
        period="matin",
        reason=AbsenceReason.CONGE,
        actor=bureau,
    )
    assert urgent.available_workers(at(11, 59)) == []
    assert urgent.available_workers(at(12, 0)) == [technicien]


def test_no_one_available_sends_nothing(bureau, open_request):
    with pytest.raises(ValidationError, match="Aucun intervenant"):
        _propose(open_request, bureau)
    assert not UrgentDispatch.objects.exists()
    assert _fresh(open_request).priority == Priority.NORMAL


def test_a_planned_intervention_is_not_proposed_to_the_team(bureau, technicien, open_request):
    later = timezone.localdate() + timedelta(days=1)
    factories.planned(bureau, [technicien], later, intervention_=open_request)
    with pytest.raises(NotPlannableError):
        _propose(open_request, bureau)


def test_first_take_plans_it_for_that_worker_and_tells_the_sender(
    bureau, technicien, technicien_b, open_request
):
    dispatch = _propose(open_request, bureau)
    result = urgent.take(dispatch.pk, actor=technicien)
    assert result.done
    job = _fresh(open_request)
    assert job.status == Status.PLANIFIEE
    assert job.appointment.slot == AppointmentSlot.HEURE
    assert _workers(job) == [technicien.pk]
    dispatch.refresh_from_db()
    assert (dispatch.state, dispatch.worker) == (State.TAKEN, technicien)
    note = Notification.objects.get(recipient=bureau)
    assert (note.kind, note.text) == (
        Kind.URGENT_TAKEN,
        f"Urgence n° {job.number} prise par Tom T.",
    )
    assert urgent.take(dispatch.pk, actor=technicien_b) == urgent.Answer(
        False, "Déjà prise par Tom T."
    )
    assert _workers(job) == [technicien.pk]
    assert _kinds(technicien_b) == [Kind.URGENT_OFFER]


def test_only_recipients_take_and_only_while_proposed(bureau, technicien, make_user, open_request):
    dispatch = _propose(open_request, bureau)
    newcomer = make_user("technicien.nouveau", role="technicien")
    with pytest.raises(PermissionDenied):
        urgent.take(dispatch.pk, actor=newcomer)
    urgent.withdraw(dispatch.pk, actor=bureau)
    assert urgent.take(dispatch.pk, actor=technicien) == urgent.Answer(
        False, urgent.NO_LONGER_OFFERED
    )
    assert _workers(open_request) == []


@pytest.mark.django_db(transaction=True)
def test_twenty_take_at_once_and_one_gets_it(bureau, make_user, request_for):
    workers = [
        make_user(
            f"technicien.{n:02d}", role="technicien", first_name=f"Prénom{n:02d}", last_name="Essai"
        )
        for n in range(20)
    ]
    job = request_for(subject="Inondation")
    dispatch = _propose(job, bureau)
    answers = _together([lambda w=w: urgent.take(dispatch.pk, actor=w) for w in workers])
    winners = [w for w, answer in zip(workers, answers, strict=True) if answer.done]
    assert len(winners) == 1
    others = {answer.message for answer in answers if not answer.done}
    assert others == {urgent.taken_by(winners[0])}
    assert others == {f"Déjà prise par {services.name_of(winners[0])}"}  # « … E. », un point
    assert _workers(job) == [winners[0].pk]
    dispatch.refresh_from_db()
    assert (dispatch.state, dispatch.worker_id) == (State.TAKEN, winners[0].pk)
    assert Notification.objects.filter(recipient=bureau, kind=Kind.URGENT_TAKEN).count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("office", ["resend", "withdraw", "new_send"])
def test_a_take_and_an_office_action_at_once_both_finish(
    office, bureau, technicien, technicien_b, request_for
):
    """Une prise et une action du bureau en même temps (R4) : aucun interblocage, chacune finit
    par un résultat ou un refus, et l'état est celui de l'un des deux ordres possibles."""
    job = request_for(subject="Inondation")
    dispatch = _propose(job, bureau)
    version = _fresh(job).version  # formulaire du bureau ouvert avant la prise
    actions = {
        "resend": lambda: urgent.resend(dispatch.pk, actor=bureau),
        "withdraw": lambda: urgent.withdraw(dispatch.pk, actor=bureau),
        "new_send": lambda: urgent.send_designated(
            job,
            worker=technicien_b,
            start=time(9, 7),
            duration=60,
            message="",
            version=version,
            actor=bureau,
        ),
    }
    took, done = _together(
        [
            _or_refusal(lambda: urgent.take(dispatch.pk, actor=technicien)),
            _or_refusal(actions[office]),
        ]
    )
    assert took is not None and done is not None  # les deux ont fini
    dispatch.refresh_from_db()
    refused = isinstance(done, ValidationError | StaleVersionError)
    if took.done:  # la prise d'abord : le bureau voit un refus, sauf le renvoi qui l'a précédée
        assert (dispatch.state, dispatch.worker_id) == (State.TAKEN, technicien.pk)
        assert _workers(job) == [technicien.pk]
        assert refused or office == "resend"
    else:  # l'action du bureau d'abord : la proposition n'est plus là
        assert took.message == urgent.NO_LONGER_OFFERED
        assert not refused and office != "resend"
        assert _workers(job) == ([technicien_b.pk] if office == "new_send" else [])


# Réponses de l'intervenant désigné (FR-019) -------------------------------------------------------


def test_acknowledgement_once_tells_the_sender(bureau, direction, technicien, open_request):
    dispatch = _send(open_request, technicien, bureau).dispatch
    assert urgent.answer(dispatch.pk, actor=technicien, accept=True).done
    dispatch.refresh_from_db()
    assert dispatch.state == State.ACKNOWLEDGED
    texts = list(Notification.objects.filter(recipient=bureau).values_list("text", flat=True))
    assert texts == [f"Urgence n° {open_request.number} prise en compte par Tom T."]
    assert _kinds(direction) == []
    assert urgent.answer(dispatch.pk, actor=technicien, accept=False) == urgent.Answer(
        False, urgent.ALREADY_ANSWERED
    )
    assert _kinds(bureau) == [Kind.URGENT_ACK]


def test_decline_tells_the_whole_office_without_the_reason(
    bureau, direction, technicien, open_request
):
    dispatch = _send(open_request, technicien, bureau).dispatch
    urgent.answer(dispatch.pk, actor=technicien, accept=False, reason="  Déjà   sur un chantier ")
    dispatch.refresh_from_db()
    assert (dispatch.state, dispatch.answer_reason) == (State.DECLINED, "Déjà sur un chantier")
    for person in (bureau, direction):
        note = Notification.objects.get(recipient=person)
        assert (note.kind, note.text) == (
            Kind.URGENT_DECLINED,
            f"Urgence n° {open_request.number} refusée par Tom T.",
        )
    assert not AuditEntry.objects.filter(new_value__contains="chantier").exists()


def test_only_the_designated_worker_answers_while_it_is_current(
    bureau, technicien, technicien_b, open_request
):
    dispatch = _send(open_request, technicien, bureau).dispatch
    with pytest.raises(PermissionDenied):
        urgent.answer(dispatch.pk, actor=technicien_b, accept=True)
    _send(open_request, technicien_b, bureau)
    assert urgent.answer(dispatch.pk, actor=technicien, accept=True) == urgent.Answer(
        False, urgent.NOT_CURRENT
    )


# Renvoi et retrait (FR-020) ---------------------------------------------------------------------


def test_resend_to_the_worker_restarts_the_delay(bureau, technicien, open_request):
    dispatch = _send(open_request, technicien, bureau).dispatch
    UrgentDispatch.objects.filter(pk=dispatch.pk).update(alerted_at=timezone.now())
    urgent.resend(dispatch.pk, actor=bureau)
    dispatch.refresh_from_db()
    assert dispatch.alerted_at is None
    assert dispatch.alert_due_at == dispatch.resent_at + timedelta(minutes=dispatch.alert_delay)
    assert _kinds(technicien) == [Kind.URGENT, Kind.URGENT]


def test_resend_to_the_team_reaches_who_is_available_now(
    bureau, technicien, make_user, open_request
):
    dispatch = _propose(open_request, bureau)
    newcomer = make_user("technicien.nouveau", role="technicien")
    urgent.resend(dispatch.pk, actor=bureau)
    assert set(dispatch.recipients.all()) == {technicien, newcomer}
    assert _kinds(newcomer) == [Kind.URGENT_OFFER]
    assert _kinds(technicien) == [Kind.URGENT_OFFER, Kind.URGENT_OFFER]


def test_resend_and_withdraw_need_the_right_state(bureau, technicien, open_request):
    dispatch = _send(open_request, technicien, bureau).dispatch
    with pytest.raises(ValidationError, match="rien n'est retiré"):
        urgent.withdraw(dispatch.pk, actor=bureau)
    with pytest.raises(PermissionDenied):
        urgent.resend(dispatch.pk, actor=technicien)
    urgent.answer(dispatch.pk, actor=technicien, accept=True)
    with pytest.raises(ValidationError, match="rien n'est renvoyé"):
        urgent.resend(dispatch.pk, actor=bureau)


def test_withdraw_closes_an_open_proposal(bureau, technicien, open_request):
    dispatch = _propose(open_request, bureau)
    urgent.withdraw(dispatch.pk, actor=bureau)
    dispatch.refresh_from_db()
    assert (dispatch.state, dispatch.closed_by) == (State.WITHDRAWN, bureau)
    assert _journal(open_request).filter(action="urgence.withdrawn").exists()


# Fermetures par le planning (D-217, R5) -----------------------------------------------------------


def test_planning_by_the_office_closes_the_proposal(bureau, technicien, technicien_b, open_request):
    dispatch = _propose(open_request, bureau)
    later = timezone.localdate() + timedelta(days=1)
    factories.planned(bureau, [technicien_b], later, intervention_=open_request)
    dispatch.refresh_from_db()
    assert dispatch.state == State.CLOSED


def test_removing_the_designated_worker_closes_the_dispatch(
    bureau, technicien, technicien_b, open_request
):
    dispatch = _send(open_request, technicien, bureau).dispatch
    factories.planned(bureau, [technicien_b], timezone.localdate(), intervention_=open_request)
    dispatch.refresh_from_db()
    assert dispatch.state == State.CLOSED


def test_moving_the_appointment_keeps_the_dispatch(bureau, technicien, open_request):
    dispatch = _send(open_request, technicien, bureau).dispatch
    later = timezone.localdate() + timedelta(days=1)
    factories.planned(bureau, [technicien], later, intervention_=open_request)
    dispatch.refresh_from_db()
    assert dispatch.state == State.SENT


def test_a_finished_intervention_closes_its_dispatch_at_the_next_minute(
    bureau, technicien, open_request
):
    dispatch = _send(open_request, technicien, bureau).dispatch
    factories.force_status(open_request, Status.TERMINEE)
    assert urgent.close_finished() == 1
    dispatch.refresh_from_db()
    assert (dispatch.state, dispatch.closed_by) == (State.CLOSED, None)
    assert urgent.close_finished() == 0


# Le travail vaut la réponse (constat R16-4, D-645) -------------------------------------------


def test_starting_the_work_counts_as_the_answer(bureau, technicien, open_request):
    """« Démarrer » par l'intervenant désigné vaut « J'ai pris connaissance » : même état, même
    notification à qui a envoyé, plus rien à confirmer ; la suite ne renvoie rien."""
    dispatch = _send(open_request, technicien, bureau).dispatch
    Notification.objects.all().delete()
    fieldwork.start(_fresh(open_request), actor=technicien, token=uuid.uuid4())
    dispatch.refresh_from_db()
    assert dispatch.state == State.ACKNOWLEDGED
    assert dispatch.answered_at is not None
    assert _kinds(bureau) == [Kind.URGENT_ACK]
    assert boxes.waiting_for(technicien) == []
    fieldwork.record_hours(
        _fresh(open_request),
        actor=technicien,
        token=uuid.uuid4(),
        day=timezone.localdate(),
        workers=[technicien],
        duration_minutes=30,
    )
    assert _kinds(bureau) == [Kind.URGENT_ACK]


def test_hours_noted_by_the_worker_count_as_the_answer(bureau, technicien, open_request):
    dispatch = _send(open_request, technicien, bureau).dispatch
    fieldwork.record_hours(
        _fresh(open_request),
        actor=technicien,
        token=uuid.uuid4(),
        day=timezone.localdate(),
        workers=[technicien],
        duration_minutes=30,
    )
    dispatch.refresh_from_db()
    assert dispatch.state == State.ACKNOWLEDGED
    assert boxes.waiting_for(technicien) == []


def test_finishing_answers_and_closes_at_once(login_client, bureau, technicien, open_request):
    """Terminée par l'intervenant désigné : l'urgence est répondue et fermée aussitôt, sans
    attendre la tâche de la minute ; la fiche du bureau ne dit plus « Sans réponse »."""
    dispatch = _send(open_request, technicien, bureau).dispatch
    Notification.objects.all().delete()
    field_ends.finish(_fresh(open_request), actor=technicien, token=uuid.uuid4())
    dispatch.refresh_from_db()
    assert (dispatch.state, dispatch.closed_by) == (State.CLOSED, technicien)
    assert dispatch.answered_at is not None
    assert _kinds(bureau) == [Kind.URGENT_ACK]
    assert boxes.waiting_for(technicien) == []
    url = reverse("interventions:detail", args=[open_request.number])
    page = login_client(bureau).get(url).content.decode()
    assert "Sans réponse" not in page
    assert "Renvoyer" not in page


def test_a_finished_or_cancelled_urgency_is_never_to_answer(
    login_client, bureau, technicien, open_request
):
    """Avant la tâche de la minute, une urgence d'une intervention terminée ou annulée n'est
    plus « à traiter » : ni sur l'accueil, ni sur la fiche ; le bureau ne lit plus « Sans
    réponse » ni « Renvoyer »."""
    dispatch = _send(open_request, technicien, bureau).dispatch
    for status in (Status.TERMINEE, Status.ANNULEE):
        factories.force_status(open_request, status)
        dispatch.refresh_from_db()
        assert dispatch.state == State.SENT
        assert boxes.waiting_for(technicien) == []
        url = reverse("interventions:detail", args=[open_request.number])
        office = login_client(bureau).get(url).content.decode()
        assert "Sans réponse" not in office
        assert "Renvoyer" not in office
        field = login_client(technicien).get(url).content.decode()
        assert "J&#x27;ai pris connaissance" not in field
        assert "J'ai pris connaissance" not in field


# Alerte au bureau (FR-021, FR-022, D-212, SC-003) -------------------------------------------------


def test_alert_after_the_delay_once_to_each_office_account(
    bureau, direction, technicien, open_request
):
    dispatch = _send(open_request, technicien, bureau).dispatch
    due = dispatch.alert_due_at
    assert urgent.fire_due_alerts(due - timedelta(seconds=1)) == 0
    assert urgent.fire_due_alerts(due) == 1
    for person in (bureau, direction):
        note = Notification.objects.get(recipient=person)
        assert (note.kind, note.text) == (
            Kind.URGENT_UNANSWERED,
            f"Urgence n° {open_request.number} sans réponse",
        )
    assert urgent.fire_due_alerts(due + timedelta(minutes=5)) == 0
    assert Notification.objects.filter(kind=Kind.URGENT_UNANSWERED).count() == 2
    dispatch.refresh_from_db()
    assert dispatch.alerted_at == due
    assert _journal(open_request).filter(action="urgence.alert", actor=None).exists()


def test_no_alert_once_answered_or_started(bureau, technicien, technicien_b, request_for):
    answered = _send(request_for(), technicien, bureau).dispatch
    urgent.answer(answered.pk, actor=technicien, accept=True)
    started = request_for()
    _send(started, technicien_b, bureau)
    factories.force_status(started, Status.EN_COURS)
    assert urgent.fire_due_alerts(timezone.now() + timedelta(hours=1)) == 0
    assert not Notification.objects.filter(kind=Kind.URGENT_UNANSWERED).exists()


def test_a_resend_allows_a_new_alert(bureau, technicien, open_request):
    dispatch = _send(open_request, technicien, bureau).dispatch
    assert urgent.fire_due_alerts(dispatch.alert_due_at) == 1
    urgent.resend(dispatch.pk, actor=bureau)
    dispatch.refresh_from_db()
    assert urgent.fire_due_alerts(dispatch.alert_due_at) == 1
    assert Notification.objects.filter(recipient=bureau, kind=Kind.URGENT_UNANSWERED).count() == 2


@pytest.mark.django_db(transaction=True)
def test_two_passes_at_once_alert_once(bureau, direction, technicien, open_request):
    dispatch = _send(open_request, technicien, bureau).dispatch
    due = dispatch.alert_due_at
    counts = _together([lambda: urgent.fire_due_alerts(due), lambda: urgent.fire_due_alerts(due)])
    assert sorted(counts) == [0, 1]
    assert Notification.objects.filter(kind=Kind.URGENT_UNANSWERED).count() == 2


def test_disabling_the_designated_worker_alerts_the_office_at_once(
    bureau, technicien, open_request
):
    dispatch = _send(open_request, technicien, bureau).dispatch
    Device.objects.create(
        user=technicien,
        endpoint="https://fcm.googleapis.com/fcm/send/appareil-fictif",
        p256dh="BAAA",
        auth="AAAA",
        name="Chrome sur Android",
    )
    technicien.is_active = False
    technicien.save()
    assert not Device.objects.filter(user=technicien).exists()
    dispatch.refresh_from_db()
    assert dispatch.alerted_at is not None
    alerts = Notification.objects.filter(recipient=bureau, kind=Kind.URGENT_UNANSWERED)
    assert alerts.count() == 1
    technicien.save()
    assert alerts.count() == 1


def test_alert_delay_applies_to_later_dispatches(direction, bureau, technicien, request_for):
    before = _send(request_for(), technicien, bureau).dispatch
    urgent.set_alert_delay(25, actor=direction)
    after = _send(request_for(), technicien, bureau).dispatch
    assert (before.alert_delay, after.alert_delay) == (10, 25)
    entry = AuditEntry.objects.get(action="notifications.alert_delay")
    assert (entry.old_value, entry.new_value, entry.actor) == ("10", "25", direction)
    urgent.set_alert_delay(25, actor=direction)
    assert AuditEntry.objects.filter(action="notifications.alert_delay").count() == 1


# États affichés (FR-023, FR-024) -----------------------------------------------------------------


def _dispatch(state, *, worker=None, mode=Mode.DESIGNATED, answered=None, resent=None):
    sent = at(9, 0)
    return UrgentDispatch(
        pk=7,
        mode=mode,
        state=state,
        worker=worker,
        sent_at=sent,
        resent_at=resent,
        alert_delay=10,
        alert_due_at=(resent or sent) + timedelta(minutes=10),
        answered_at=answered,
    )


def test_state_texts_tones_and_ranks(technicien):
    early, late = at(9, 5), at(9, 30)
    sent = _dispatch(State.SENT, worker=technicien)
    assert urgent.state_of(sent, Status.PLANIFIEE, early) == UrgentState(
        "Envoyée à Tom T. · 09:00", "wait", 1, 7, "En attente"
    )
    assert urgent.state_of(sent, Status.PLANIFIEE, late) == UrgentState(
        "Sans réponse depuis 09:10", "late", 0, 7, "Sans réponse"
    )
    # « En cours » : quelqu'un est sur place, jamais « sans réponse » (D-212).
    assert urgent.state_of(sent, Status.EN_COURS, late).tone == "wait"
    proposed = _dispatch(State.PROPOSED, mode=Mode.TEAM)
    assert urgent.state_of(proposed, Status.A_PLANIFIER, early) == UrgentState(
        "Proposée à l'équipe · 09:00", "wait", 1, 7, "Proposée"
    )
    assert urgent.state_of(proposed, Status.A_PLANIFIER, late).tone == "late"
    declined = _dispatch(State.DECLINED, worker=technicien, answered=at(9, 3))
    assert urgent.state_of(declined, Status.PLANIFIEE, late) == UrgentState(
        "Refusée par Tom T.", "refused", 0, 7, "Refusée"
    )
    taken = _dispatch(State.TAKEN, worker=technicien, mode=Mode.TEAM, answered=at(9, 4))
    assert urgent.state_of(taken, Status.PLANIFIEE, late) == UrgentState(
        "Prise par Tom T. à 09:04", "ok", 3, 7, "Prise"
    )
    known = _dispatch(State.ACKNOWLEDGED, worker=technicien, answered=at(9, 2))
    assert urgent.state_of(known, Status.PLANIFIEE, late) == UrgentState(
        "Prise en compte par Tom T. à 09:02", "ok", 3, 7, "Prise en compte"
    )
    again = _dispatch(State.SENT, worker=technicien, resent=at(9, 20))
    assert urgent.state_of(again, Status.PLANIFIEE, at(9, 25)).text == "Envoyée à Tom T. · 09:20"


def test_states_read_once_and_give_only_the_page(
    bureau, technicien, technicien_b, request_for, django_assert_num_queries
):
    first, second, third = request_for(), request_for(), request_for()
    _send(first, technicien, bureau)
    _send(second, technicien_b, bureau)
    page = [_fresh(first), _fresh(third)]
    urgent.states(page)  # l'équipe, pour les noms courts, se lit une fois par page (D-768)
    with django_assert_num_queries(1):
        found = urgent.states(page)
    assert set(found) == {first.pk}
    with django_assert_num_queries(1):
        assert urgent.states([]) == {}
    factories.force_status(first, Status.TERMINEE)
    assert urgent.states([_fresh(first)]) == {}


def test_states_of_disabled_accounts_keep_their_name(bureau, technicien, open_request):
    dispatch = _send(open_request, technicien, bureau).dispatch
    get_user_model().objects.filter(pk=technicien.pk).update(is_active=False)
    found = urgent.states([_fresh(open_request)])
    assert found[open_request.pk].dispatch_id == dispatch.pk
    assert "Tom T." in found[open_request.pk].text
