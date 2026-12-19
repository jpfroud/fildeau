"""Demandes de correction des heures (lot F6, spec 015, US5, FR-028, FR-029, research.md R8).

La personne suivie demande une correction pour un de ses jours, même dans une semaine
validée ; elle la retire tant qu'elle est en attente ; la Direction y répond, ce qui la
traite. Rien ne s'efface (B-77). Le journal garde le jour et l'état, jamais le message ni la
réponse. La demande et la réponse notifient par ``notify``, après la transaction.
"""

from datetime import date
from functools import partial

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404
from django.utils import timezone

from apps.core.audit import record

from . import days, guard, notify
from .models import MAX_MESSAGE, CorrectionRequest, RequestStatus

# Au plus cinq demandes envoyées par personne et par jour, retirées comprises (data-model.md).
DAILY_LIMIT = 5
NOT_TRACKED = "Vos heures ne sont pas suivies : aucune demande de correction n'est possible."
FUTURE_DAY = "Une correction se demande pour aujourd'hui ou un jour passé."
BEFORE_START = "Ce jour est avant votre entrée en fonction : il n'a pas d'heures à corriger."
MESSAGE_REQUIRED = f"Écrivez ce qu'il faut corriger : de 1 à {MAX_MESSAGE} caractères."
MESSAGE_TOO_LONG = f"La demande fait {MAX_MESSAGE} caractères au plus."
ANSWER_TOO_LONG = f"La réponse fait {MAX_MESSAGE} caractères au plus."
ALREADY_PENDING = (
    "Une demande pour ce jour est déjà en attente : retirez-la pour en écrire une autre."
)
TOO_MANY = (
    f"Vous avez déjà envoyé {DAILY_LIMIT} demandes aujourd'hui : réessayez demain, "
    "ou parlez-en directement à la Direction."
)
NOT_PENDING = "Cette demande n'est plus en attente : rien n'a changé."
GONE = "Cette demande n'est plus en attente : elle a été retirée ou déjà traitée."


def journal_value(request: CorrectionRequest) -> str:
    """« 22.12.2026 · En attente » : le jour et l'état, jamais le message (FR-029)."""
    return f"{request.day:%d.%m.%Y} · {request.get_status_display()}"


def _journal(action, request, actor, *, old="") -> None:
    record(
        action,
        actor=actor,
        object_type="hours_request",
        object_id=request.pk,
        field=request.worker.display_name[:100],
        old_value=old,
        new_value=journal_value(request),
    )


def _after_commit(request, event: str, actor) -> None:
    transaction.on_commit(partial(notify.notify_request, request, event, actor))


@transaction.atomic
def create(person, *, day: date, message: str) -> CorrectionRequest:
    """La personne suivie demande une correction pour un de ses jours (FR-028)."""
    if not days.tracked(person):
        raise ValidationError(NOT_TRACKED)
    today = timezone.localdate()
    if day > today:
        raise ValidationError(FUTURE_DAY)
    if day < days.first_day(person):
        raise ValidationError(BEFORE_START)
    message = (message or "").strip()
    if not message:
        raise ValidationError(MESSAGE_REQUIRED)
    if len(message) > MAX_MESSAGE:
        raise ValidationError(MESSAGE_TOO_LONG)
    # Le verrou du compte sérialise les envois d'une même personne : la limite du jour et la
    # demande en attente se comptent sans course (l'index unique reste le filet).
    guard.lock_accounts([person.pk])
    now = timezone.now()
    mine = CorrectionRequest.objects.filter(worker=person)
    if mine.filter(day=day, status=RequestStatus.PENDING).exists():
        raise ValidationError(ALREADY_PENDING)
    if mine.filter(created_at__date=timezone.localdate(now)).count() >= DAILY_LIMIT:
        raise ValidationError(TOO_MANY)
    try:
        with transaction.atomic():
            request = CorrectionRequest.objects.create(
                worker=person, day=day, message=message, created_at=now
            )
    except IntegrityError as error:
        raise ValidationError(ALREADY_PENDING) from error
    _journal("hours_request.add", request, person)
    _after_commit(request, "request", person)
    return request


def _locked(request_id: int, **scope) -> CorrectionRequest:
    request = (
        CorrectionRequest.objects.select_for_update(of=("self",))
        .select_related("worker")
        .filter(pk=request_id, **scope)
        .first()
    )
    if request is None:
        raise Http404("Demande de correction introuvable.")
    return request


@transaction.atomic
def withdraw(request_id: int, *, actor) -> bool:
    """La personne retire sa demande en attente (404 pour celle d'un autre) ; faux si elle
    n'est plus en attente. Personne n'est notifié."""
    request = _locked(request_id, worker=actor)
    if not request.is_pending:
        return False
    old = journal_value(request)
    request.status = RequestStatus.WITHDRAWN
    request.withdrawn_at = timezone.now()
    request.save(update_fields=["status", "withdrawn_at"])
    _journal("hours_request.withdraw", request, actor, old=old)
    return True


@transaction.atomic
def answer(request_id: int, *, actor, text: str = "") -> CorrectionRequest:
    """La Direction répond à une demande en attente (0 à 500 caractères), ce qui la traite et
    notifie la personne (FR-029)."""
    if not actor.allows("direction"):
        raise PermissionDenied
    text = (text or "").strip()
    if len(text) > MAX_MESSAGE:
        raise ValidationError(ANSWER_TOO_LONG)
    request = _locked(request_id)
    if not request.is_pending:
        raise ValidationError(GONE)
    old = journal_value(request)
    request.status = RequestStatus.ANSWERED
    request.answered_at = timezone.now()
    request.answered_by = actor
    request.answer = text
    request.save(update_fields=["status", "answered_at", "answered_by", "answer"])
    _journal("hours_request.answer", request, actor, old=old)
    _after_commit(request, "answer", actor)
    return request
