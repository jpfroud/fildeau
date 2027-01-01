"""Envois d'urgence (D-217, FR-014 à FR-025) : seul module qui écrit ``UrgentDispatch`` (R1).

Envoi désigné, proposition à l'équipe, réponses, prise, renvoi, retrait, fermetures, alerte au
bureau (D-212) et états affichés. Toutes les écritures prennent les verrous dans le même
ordre : l'intervention, puis l'envoi (revue technique, R4). L'alerte et les fermetures de la
tâche de la minute ne verrouillent que l'envoi, sans attendre (``skip_locked``).
"""

import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import here_q
from apps.core.audit import record
from apps.interventions import absences, meetings
from apps.interventions import services as planning
from apps.interventions.access import check_office
from apps.interventions.appointments import Appointment, AppointmentSlot, long_date
from apps.interventions.extensions import UrgentState
from apps.interventions.models import Intervention, Status

from . import services
from .models import (
    DURATIONS,
    MAX_MESSAGE,
    OPEN_STATES,
    WAITING_STATES,
    Kind,
    Mode,
    NotificationSettings,
    State,
    UrgentDispatch,
)

logger = logging.getLogger(__name__)

# FR-014 : désigné pour « À planifier », « À poursuivre » ou « Planifiée » ; l'équipe, sans
# « Planifiée » ; jamais « En cours » ni après.
DESIGNATED_STATUSES = (Status.A_PLANIFIER, Status.A_POURSUIVRE, Status.PLANIFIEE)
TEAM_STATUSES = (Status.A_PLANIFIER, Status.A_POURSUIVRE)
# Alerte au bureau tant que l'intervention attend quelqu'un : une « En cours » a quelqu'un sur
# place (D-212).
ALERT_STATUSES = (Status.A_PLANIFIER, Status.PLANIFIEE, Status.A_POURSUIVRE)
STEP = 5
LAST_START = 23 * 60 + 50
LAST_END = 23 * 60 + 55

NO_ONE_AVAILABLE = (
    "Aucun intervenant n'est disponible à cette heure (tous absents ou sans compte actif) : "
    "rien n'est envoyé. Choisissez un intervenant."
)
NO_LONGER_OFFERED = "Cette urgence n'est plus proposée."
ALREADY_ANSWERED = "Vous avez déjà répondu à cette urgence."
NOT_WAITING = "Cette urgence n'attend plus de réponse : rien n'est renvoyé."
NOT_OPEN = "Cette proposition n'est plus ouverte : rien n'est retiré."
NOT_CURRENT = "Cette urgence n'est plus en cours : votre réponse n'est pas nécessaire."
NOT_A_WORKER = (
    "{name} ne peut pas recevoir l'urgence : ce compte est désactivé ou n'intervient pas "
    "sur le terrain."
)


# Rendez-vous d'une urgence ---------------------------------------------------------------------


def _clock(minute: int) -> time:
    return time(minute // 60, minute % 60)


def round_down(moment: time) -> int:
    """Minute du jour arrondie aux 5 minutes, vers le bas (FR-015)."""
    minute = moment.hour * 60 + moment.minute
    return minute - minute % STEP


def urgent_appointment(day: date, start: time, duration: int) -> Appointment:
    """Aujourd'hui, « Heures précises » : début arrondi, fin = début + durée, au plus 23:55
    (un début après 23:50 devient 23:50 ; D-217)."""
    first = min(round_down(start), LAST_START)
    last = min(first + duration, LAST_END)
    return Appointment(day, day, AppointmentSlot.HEURE, _clock(first), _clock(last))


def _starts_at(appointment: Appointment) -> datetime:
    moment = datetime.combine(appointment.start_date, appointment.start_time)
    return timezone.make_aware(moment)


# Destinataires ---------------------------------------------------------------------------------


def away_now(now: datetime) -> set[int]:
    """Personnes absentes à ce moment (congé, maladie…), sans les rendez-vous simples : une
    personne en séance est « En rendez-vous », jamais « absent maintenant » (FR-009 de la
    spécification 025 ; relecture de f4)."""
    local = timezone.localtime(now)
    return absences.away_at(local.date(), local.hour * 60 + local.minute)


def available_workers(now: datetime, *, exclude=None) -> list:
    """Intervenants actifs sans absence ni rendez-vous simple qui couvre ce moment (FR-017 ;
    spécification 025, R6), sauf l'auteur."""
    local = timezone.localtime(now)
    minute = local.hour * 60 + local.minute
    away = away_now(now) | meetings.busy_at(local.date(), minute)
    people = (
        get_user_model()
        .objects.reachable(local.date())
        .filter(is_field_worker=True)
        .exclude(pk__in=away)
        .order_by("last_name", "first_name", "pk")
    )
    if exclude is not None:
        people = people.exclude(pk=exclude.pk)
    return list(people)


# Journal ---------------------------------------------------------------------------------------


def unreached_text(people) -> str:
    """Qui ne sera pas averti, en une phrase (constat R16-2) : personne sans appareil inscrit,
    rien ne sonne chez elle ; vide quand chacun reçoit les notifications."""
    people = list(people)
    receiving = services.with_devices(people)
    missing = [person for person in people if person.pk not in receiving]
    if not missing:
        return ""
    if len(missing) == 1:
        return f"{services.name_of(missing[0])} ne reçoit pas les notifications."
    names = ", ".join(services.name_of(person) for person in missing)
    return f"{len(missing)} ne reçoivent pas les notifications : {names.rstrip('.')}."


def _journal(action: str, dispatch: UrgentDispatch, actor, value: str) -> None:
    """Journal de l'intervention (bureau seulement) : jamais le message ni la raison donnée."""
    record(
        action,
        actor=actor,
        object_type="intervention",
        object_id=dispatch.intervention_id,
        field="urgent",
        new_value=value,
    )


# Verrous : l'intervention, puis l'envoi (R4) ------------------------------------------------------


def _lock(dispatch_id: int) -> tuple[Intervention, UrgentDispatch]:
    found = UrgentDispatch.objects.filter(pk=dispatch_id).values_list("intervention_id", flat=True)
    intervention_id = found.first()
    if intervention_id is None:
        raise UrgentDispatch.DoesNotExist
    current = Intervention.objects.select_for_update().get(pk=intervention_id)
    dispatch = UrgentDispatch.objects.select_for_update().get(pk=dispatch_id)
    dispatch.intervention = current
    return current, dispatch


def _close(dispatch: UrgentDispatch, state: str, actor, now: datetime) -> None:
    dispatch.state = state
    dispatch.closed_at = now
    dispatch.closed_by = actor if getattr(actor, "is_authenticated", False) else None
    dispatch.save(update_fields=["state", "closed_at", "closed_by"])
    _journal(f"urgence.{state}", dispatch, actor, State(state).label)


def _replace_open(current: Intervention, actor, now: datetime) -> None:
    """L'urgence encore ouverte de l'intervention est remplacée (une seule ouverte)."""
    for old in UrgentDispatch.objects.select_for_update().filter(
        intervention=current, state__in=OPEN_STATES
    ):
        _close(old, State.REPLACED, actor, now)


def _check_duration(duration: int) -> int:
    if duration not in DURATIONS:
        raise ValidationError("Choisissez une durée de la liste.")
    return duration


def _new_dispatch(current, *, mode, state, actor, now, duration, message, worker=None, start=None):
    delay = NotificationSettings.load().alert_delay
    return UrgentDispatch.objects.create(
        intervention=current,
        mode=mode,
        state=state,
        sent_by=actor,
        sent_at=now,
        worker=worker,
        starts_at=start,
        duration_minutes=duration,
        message=" ".join(str(message or "").split())[:MAX_MESSAGE],
        alert_delay=delay,
        alert_due_at=now + timedelta(minutes=delay),
    )


# Envois du bureau --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Sent:
    dispatch: UrgentDispatch
    conflicts: list
    absences: list


@transaction.atomic
def send_designated(
    intervention, *, worker, start: time, duration: int, message: str, version: int, actor
) -> Sent:
    """Envoi à un intervenant désigné (FR-016) : priorité « Urgente », planifiée aujourd'hui avec
    ces heures et ce seul intervenant, « Planifiée », journalisée, notifiée (« Urgence n° … »).
    Les intervenants remplacés reçoivent leur retrait (auditeur du planning). Envoi à soi-même :
    aucune notification, prise en compte aussitôt."""
    check_office(actor)
    _check_duration(duration)
    if not worker.allows("field"):
        raise ValidationError(NOT_A_WORKER.format(name=worker.display_name))
    current = planning.mark_urgent(
        intervention, version=version, actor=actor, statuses=DESIGNATED_STATUSES
    )
    now = timezone.now()
    _replace_open(current, actor, now)
    appointment = urgent_appointment(timezone.localdate(now), start, duration)
    result = planning.plan_urgent(current, appointment=appointment, workers=[worker], actor=actor)
    dispatch = _new_dispatch(
        current,
        mode=Mode.DESIGNATED,
        state=State.SENT,
        actor=actor,
        now=now,
        duration=duration,
        message=message,
        worker=worker,
        start=_starts_at(appointment),
    )
    dispatch.recipients.set([worker])
    if worker.pk == actor.pk:
        dispatch.state, dispatch.answered_at = State.ACKNOWLEDGED, now
        dispatch.save(update_fields=["state", "answered_at"])
    else:
        services.notify(
            [worker],
            Kind.URGENT,
            actor=actor,
            intervention=current,
            dispatch=dispatch,
            # Le jour écrit, comme les autres lignes de la cloche : « aujourd'hui » serait faux le
            # lendemain (constat R19-3). L'écran verrouillé ne dit que la sorte et le numéro.
            facts=f" : {long_date(appointment.start_date, False)}, {appointment.start_time:%H:%M}",
        )
    _journal(
        "urgence.send",
        dispatch,
        actor,
        f"à {worker.display_name}, aujourd'hui à {appointment.start_time:%H:%M}",
    )
    return Sent(dispatch, result.conflicts, result.absences)


@transaction.atomic
def propose_to_team(intervention, *, duration: int, message: str, version: int, actor):
    """Proposition à l'équipe (FR-017) : priorité « Urgente », statut, rendez-vous et
    intervenants inchangés jusqu'à la prise ; chaque intervenant actif sans absence à cette
    heure est notifié ; aucun : refusée, rien n'est changé."""
    check_office(actor)
    _check_duration(duration)
    current = planning.mark_urgent(
        intervention, version=version, actor=actor, statuses=TEAM_STATUSES
    )
    now = timezone.now()
    recipients = available_workers(now, exclude=actor)
    if not recipients:
        raise ValidationError(NO_ONE_AVAILABLE)
    _replace_open(current, actor, now)
    dispatch = _new_dispatch(
        current,
        mode=Mode.TEAM,
        state=State.PROPOSED,
        actor=actor,
        now=now,
        duration=duration,
        message=message,
    )
    dispatch.recipients.set(recipients)
    services.notify(
        recipients, Kind.URGENT_OFFER, actor=actor, intervention=current, dispatch=dispatch
    )
    count = len(recipients)
    _journal("urgence.propose", dispatch, actor, f"à {count} intervenant{'s' if count > 1 else ''}")
    return dispatch


NO_LONGER_HERE = (
    "{name} n'intervient plus : personne n'a été prévenu. Choisissez quelqu'un d'autre avec "
    "« Nouvel envoi »."
)


def can_answer(dispatch) -> bool:
    """Faux pour une urgence envoyée à une personne qui n'intervient plus (D-901)."""
    return dispatch.mode != Mode.DESIGNATED or dispatch.worker.allows("field")


@transaction.atomic
def resend(dispatch_id: int, *, actor) -> UrgentDispatch:
    """Renvoi (FR-020) : mêmes destinataires, ou pour l'équipe les disponibles du moment ; le
    délai d'alerte repart et une nouvelle alerte devient possible."""
    check_office(actor)
    current, dispatch = _lock(dispatch_id)
    if dispatch.state not in WAITING_STATES:
        raise ValidationError(NOT_WAITING)
    now = timezone.now()
    if dispatch.mode == Mode.DESIGNATED:
        if not can_answer(dispatch):
            raise ValidationError(NO_LONGER_HERE.format(name=dispatch.worker.display_name))
        targets, kind = [dispatch.worker], Kind.URGENT
    else:
        targets, kind = available_workers(now, exclude=actor), Kind.URGENT_OFFER
        if not targets:
            raise ValidationError(NO_ONE_AVAILABLE)
        dispatch.recipients.add(*targets)
    dispatch.resent_at = now
    dispatch.alert_due_at = now + timedelta(minutes=dispatch.alert_delay)
    dispatch.alerted_at = None
    dispatch.save(update_fields=["resent_at", "alert_due_at", "alerted_at"])
    services.notify(targets, kind, actor=actor, intervention=current, dispatch=dispatch)
    count = len(targets)
    _journal("urgence.resend", dispatch, actor, f"à {count} intervenant{'s' if count > 1 else ''}")
    return dispatch


@transaction.atomic
def withdraw(dispatch_id: int, *, actor) -> UrgentDispatch:
    """Retrait d'une proposition à l'équipe encore ouverte (FR-020)."""
    check_office(actor)
    _, dispatch = _lock(dispatch_id)
    if dispatch.state != State.PROPOSED:
        raise ValidationError(NOT_OPEN)
    _close(dispatch, State.WITHDRAWN, actor, timezone.now())
    return dispatch


# Réponses des intervenants -------------------------------------------------------------------


@dataclass(frozen=True)
class Answer:
    done: bool
    message: str


@transaction.atomic
def answer(dispatch_id: int, *, actor, accept: bool, reason: str = "") -> Answer:
    """« J'ai pris connaissance » ou « Je ne peux pas », une fois, par l'intervenant désigné
    (FR-019) : la première notifie qui a envoyé, la seconde tout le bureau."""
    current, dispatch = _lock(dispatch_id)
    if dispatch.mode != Mode.DESIGNATED or dispatch.worker_id != actor.pk:
        raise PermissionDenied
    if dispatch.answered_at is not None:
        return Answer(False, ALREADY_ANSWERED)
    if dispatch.state != State.SENT:
        return Answer(False, NOT_CURRENT)
    now = timezone.now()
    dispatch.answered_at = now
    if accept:
        dispatch.state = State.ACKNOWLEDGED
        recipients, kind = [dispatch.sent_by_id], Kind.URGENT_ACK
        message = "Merci : le bureau voit que vous avez pris connaissance de l'urgence."
    else:
        dispatch.state = State.DECLINED
        dispatch.answer_reason = " ".join(str(reason or "").split())[:MAX_MESSAGE]
        recipients, kind = services.office_accounts(), Kind.URGENT_DECLINED
        message = "C'est noté : le bureau est prévenu que vous ne pouvez pas la prendre."
    dispatch.save(update_fields=["state", "answered_at", "answer_reason"])
    services.notify(
        recipients,
        kind,
        actor=actor,
        intervention=current,
        dispatch=dispatch,
        facts=f" par {services.name_of(actor)}",
    )
    _journal("urgence.answer", dispatch, actor, State(dispatch.state).label)
    return Answer(True, message)


def taken_by(worker) -> str:
    """« Déjà prise par Tom T. » : un seul point quand le nom finit par son initiale."""
    text = f"Déjà prise par {services.name_of(worker)}"
    return text if text.endswith(".") else f"{text}."


@transaction.atomic
def take(dispatch_id: int, *, actor) -> Answer:
    """« Je la prends » (FR-018, SC-002) : la première prise planifie l'intervention
    aujourd'hui avec ce seul intervenant, dès l'heure de la réponse arrondie ; les autres
    reçoivent « Déjà prise par <nom> » ou « n'est plus proposée », sans rien changer."""
    current, dispatch = _lock(dispatch_id)
    if dispatch.mode != Mode.TEAM or not dispatch.recipients.filter(pk=actor.pk).exists():
        raise PermissionDenied
    if dispatch.state == State.TAKEN:
        return Answer(False, taken_by(dispatch.worker))
    if dispatch.state != State.PROPOSED:
        return Answer(False, NO_LONGER_OFFERED)
    if not actor.allows("field"):
        return Answer(False, "Votre compte ne peut plus prendre d'intervention.")
    now = timezone.now()
    local = timezone.localtime(now)
    appointment = urgent_appointment(local.date(), local.time(), dispatch.duration_minutes)
    planning.plan_urgent(current, appointment=appointment, workers=[actor], actor=actor)
    dispatch.state = State.TAKEN
    dispatch.worker = actor
    dispatch.starts_at = _starts_at(appointment)
    dispatch.answered_at = now
    dispatch.save(update_fields=["state", "worker", "starts_at", "answered_at"])
    services.notify(
        [dispatch.sent_by_id],
        Kind.URGENT_TAKEN,
        actor=actor,
        intervention=current,
        dispatch=dispatch,
        facts=f" par {services.name_of(actor)}",
    )
    _journal(
        "urgence.take",
        dispatch,
        actor,
        f"par {actor.display_name}, aujourd'hui à {appointment.start_time:%H:%M}",
    )
    return Answer(
        True,
        f"C'est noté : l'intervention {current.number} est à vous, aujourd'hui dès "
        f"{appointment.start_time:%H:%M}.",
    )


# Fermetures ------------------------------------------------------------------------------------


def close_for_planning(intervention, before, after, actor) -> None:
    """Appelé par l'auditeur du planning, dans sa transaction (intervention déjà verrouillée) :
    une proposition planifiée par le bureau n'est plus proposée ; un envoi dont l'intervenant
    est retiré est fermé (D-217) ; tout envoi d'une intervention annulée ou terminée aussi (R5).
    """
    now = timezone.now()
    for dispatch in UrgentDispatch.objects.select_for_update().filter(
        intervention=intervention, state__in=OPEN_STATES
    ):
        finished = after.status not in planning.PLANNABLE
        planned = dispatch.state == State.PROPOSED and after.status in (
            Status.PLANIFIEE,
            Status.EN_COURS,
        )
        removed = (
            dispatch.state != State.PROPOSED
            and dispatch.worker_id is not None
            and dispatch.worker_id not in after.workers
        )
        if finished or planned or removed:
            _close(dispatch, State.CLOSED, actor, now)


def on_field_work(intervention, actor) -> None:
    """Auditeur du terrain (``extensions.field_worked``), dans sa transaction : « Démarrer », des
    heures notées ou la visite enregistrée par l'intervenant désigné valent « J'ai pris
    connaissance » (constat R16-4, D-645), avec la même trace et la même notification qu'avec le
    bouton. Une intervention sortie du planning (terminée) ferme aussitôt ses envois (R5)."""
    now = timezone.now()
    for dispatch in UrgentDispatch.objects.select_for_update().filter(
        intervention=intervention, state__in=OPEN_STATES
    ):
        answering = (
            dispatch.mode == Mode.DESIGNATED
            and dispatch.state == State.SENT
            and dispatch.worker_id == actor.pk
        )
        if answering:
            dispatch.state = State.ACKNOWLEDGED
            dispatch.answered_at = now
            dispatch.save(update_fields=["state", "answered_at"])
            services.notify(
                [dispatch.sent_by_id],
                Kind.URGENT_ACK,
                actor=actor,
                intervention=intervention,
                dispatch=dispatch,
                facts=f" par {services.name_of(actor)}",
            )
            _journal("urgence.answer", dispatch, actor, State.ACKNOWLEDGED.label)
        if intervention.status not in planning.PLANNABLE:
            _close(dispatch, State.CLOSED, actor, now)


def close_finished() -> int:
    """Envois encore ouverts d'une intervention sortie du planning sans passer par le bureau
    (terminée par le technicien, par exemple) : fermés par la tâche de la minute (R5)."""
    count = 0
    now = timezone.now()
    candidates = (
        UrgentDispatch.objects.filter(state__in=OPEN_STATES)
        .exclude(intervention__status__in=planning.PLANNABLE)
        .values_list("pk", flat=True)
    )
    for pk in list(candidates):
        with transaction.atomic():
            dispatch = (
                UrgentDispatch.objects.select_for_update(skip_locked=True)
                .filter(pk=pk, state__in=OPEN_STATES)
                .first()
            )
            if dispatch is not None:
                _close(dispatch, State.CLOSED, None, now)
                count += 1
    return count


# Alerte au bureau (D-212) ---------------------------------------------------------------------


def fire_due_alerts(now: datetime | None = None) -> int:
    """Envois en attente, sans alerte, arrivés à échéance ou dont l'intervenant désigné est
    désactivé ou parti (D-868) : une alerte à chaque compte actif du bureau, une seule fois
    (FR-021, FR-022)."""
    now = now or timezone.now()
    due = Q(alert_due_at__lte=now) | (
        Q(mode=Mode.DESIGNATED) & ~here_q("worker__", timezone.localdate(now))
    )
    candidates = UrgentDispatch.objects.filter(
        due,
        state__in=WAITING_STATES,
        alerted_at__isnull=True,
        intervention__status__in=ALERT_STATUSES,
    ).values_list("pk", flat=True)
    return fire_alerts(list(candidates), now)


def fire_alerts(dispatch_ids, now: datetime | None = None) -> int:
    """Une transaction par envoi, verrouillé sans attendre ; ``alerted_at`` est noté avec les
    notifications : deux passes en même temps ne doublent rien (SC-003). Seule façon d'alerter,
    pour la tâche de la minute comme pour la désactivation d'un compte (R19)."""
    now = now or timezone.now()
    count, failure = 0, None
    for pk in dispatch_ids:
        try:
            count += _fire_alert(pk, now)
        except Exception as error:
            # Une alerte en échec n'empêche pas les suivantes ; l'échec se voit ensuite (D-903).
            logger.error("alerte d'une urgence en échec (%s)", type(error).__name__)
            failure = error
    if failure is not None:
        raise failure
    return count


@transaction.atomic
def _fire_alert(pk: int, now: datetime) -> bool:
    """Vrai si le bureau vient d'être alerté de cet envoi."""
    dispatch = (
        UrgentDispatch.objects.select_for_update(skip_locked=True)
        .filter(pk=pk, state__in=WAITING_STATES, alerted_at__isnull=True)
        .first()
    )
    if dispatch is None:
        return False
    intervention = Intervention.objects.get(pk=dispatch.intervention_id)
    inactive = dispatch.mode == Mode.DESIGNATED and not dispatch.worker.still_here(
        timezone.localdate(now)
    )
    if intervention.status not in ALERT_STATUSES:
        return False
    if not (dispatch.alert_due_at <= now or inactive):
        return False
    dispatch.alerted_at = now
    dispatch.save(update_fields=["alerted_at"])
    services.notify(
        services.office_accounts(),
        Kind.URGENT_UNANSWERED,
        actor=None,
        intervention=intervention,
        dispatch=dispatch,
    )
    _journal("urgence.alert", dispatch, None, "le bureau est alerté")
    return True


@transaction.atomic
def set_alert_delay(minutes: int, *, actor) -> bool:
    """Réglage de la Direction (FR-021, D-219) : vaut pour les envois suivants. Rend ``False``,
    sans rien écrire, quand c'est déjà celui-là."""
    NotificationSettings.load()
    found = NotificationSettings.objects.select_for_update().get(pk=1)
    before = found.alert_delay
    if before == minutes:
        return False
    found.alert_delay = minutes
    found.updated_at = timezone.now()
    found.updated_by = actor
    found.save()
    record(
        "notifications.alert_delay",
        actor=actor,
        object_type="notifications",
        object_id=1,
        field="alert_delay",
        old_value=before,
        new_value=minutes,
    )
    return True


def on_deactivated(user) -> None:
    """Compte désactivé (FR-007, FR-022) : ses appareils sont retirés et les urgences qui
    l'attendaient alertent le bureau aussitôt ; sans effet la deuxième fois (R19)."""
    services.forget_devices(user)
    waiting = UrgentDispatch.objects.filter(
        mode=Mode.DESIGNATED, worker=user, state=State.SENT, alerted_at__isnull=True
    ).values_list("pk", flat=True)
    fire_alerts(list(waiting))


# États affichés (FR-023, FR-024) ----------------------------------------------------------------


def state_of(dispatch: UrgentDispatch, status: str, now: datetime) -> UrgentState:
    """Texte de FR-023, ton (sans réponse, refusée, en attente, prise) et rang de FR-024."""
    sent = timezone.localtime(dispatch.resent_at or dispatch.sent_at)
    who = services.name_of(dispatch.worker) if dispatch.worker_id else ""
    pk = dispatch.pk
    if dispatch.is_late(now) and status != Status.EN_COURS:
        late = f"Sans réponse depuis {timezone.localtime(dispatch.alert_due_at):%H:%M}"
        return UrgentState(late, "late", 0, pk, "Sans réponse")
    if dispatch.state == State.DECLINED:
        return UrgentState(f"Refusée par {who}", "refused", 0, pk, "Refusée")
    if dispatch.state == State.SENT:
        return UrgentState(f"Envoyée à {who} · {sent:%H:%M}", "wait", 1, pk, "En attente")
    if dispatch.state == State.PROPOSED:
        return UrgentState(f"Proposée à l'équipe · {sent:%H:%M}", "wait", 1, pk, "Proposée")
    answered = timezone.localtime(dispatch.answered_at or dispatch.sent_at)
    if dispatch.state == State.TAKEN:
        return UrgentState(f"Prise par {who} à {answered:%H:%M}", "ok", 3, pk, "Prise")
    text = f"Prise en compte par {who} à {answered:%H:%M}"
    return UrgentState(text, "ok", 3, pk, "Prise en compte")


def states(interventions) -> dict[int, UrgentState]:
    """Lecteur inscrit dans ``interventions.extensions`` : exactement une lecture par page,
    quelle que soit la page (T023), des urgences ouvertes d'une intervention encore au planning
    (R5) ; elles sont peu nombreuses (une au plus par intervention). Seules celles des
    interventions de la page sont rendues."""
    status = {item.pk: item.status for item in interventions if item.status in planning.PLANNABLE}
    now = timezone.now()
    found = UrgentDispatch.objects.filter(
        state__in=OPEN_STATES, intervention__status__in=planning.PLANNABLE
    ).select_related("worker")
    return {
        dispatch.intervention_id: state_of(dispatch, status[dispatch.intervention_id], now)
        for dispatch in found
        if dispatch.intervention_id in status
    }


def open_dispatch(intervention) -> UrgentDispatch | None:
    return (
        UrgentDispatch.objects.filter(intervention=intervention, state__in=OPEN_STATES)
        .select_related("worker", "sent_by")
        .first()
    )
