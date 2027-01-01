"""Demandes de congé et décisions (D-183, FR-007 à FR-012, data-model.md).

Chaque employé demande pour lui seul ; la Direction accepte, refuse, retire, ou saisit
directement un congé accepté. Une demande est décidée une seule fois : sa ligne est relue sous
verrou. Deux demandes en attente ou acceptées d'un même employé ne se chevauchent jamais : la
ligne de son compte est verrouillée pendant la vérification (même verrou que les absences).

Acceptée, la demande d'un intervenant devient une absence « Congé » du planning, par la
fonction du planning (mêmes contrôles et alertes) ; la garde ``removal_guard`` refuse de la
retirer au planning tant que le congé est accepté (revue R9). Le journal ne reçoit jamais la
remarque ni le motif. ``notify.notify_leave_decision`` est appelé après la validation (D-188).
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core import dates
from apps.core.audit import record
from apps.core.templatetags.texts import period_text
from apps.core.working_hours import company_hours
from apps.interventions import absences
from apps.interventions.models import AbsenceReason, AppointmentSlot

from . import balance, holidays, notify, schedules
from .employees import check_direction
from .models import KIND_LABELS, LeaveEntitlement, LeaveRequest, LeaveStatus

MAX_DAYS = 366
ALREADY_DECIDED = "Cette demande est déjà décidée : rien n'a changé."
NOT_ACCEPTED = "Ce congé n'est pas accepté : rien n'a changé."
OVERLAP = "Ces jours chevauchent une autre demande en attente ou acceptée : {when}."
NOT_WORKED = "Vous ne travaillez pas ces jours-là : ils sont déjà libres."
PAST = "Le premier jour est déjà passé : choisissez aujourd'hui ou plus tard."
INACTIVE = "Ce compte est désactivé : le congé ne peut pas être ajouté au planning."
LINKED = (
    "Cette absence vient d'un congé accepté : retirez le congé dans « Congés / Vacances » "
    "(la fiche de l'employé)."
)
TOO_LONG = f"Une demande couvre {MAX_DAYS} jours au plus : faites-en deux."
CLOSURE_TOO_LONG = f"Une fermeture couvre {MAX_DAYS}\u00a0jours au plus\u00a0: faites-en deux."
END_BEFORE_START = "Le dernier jour ne peut pas précéder le premier."


@dataclass(frozen=True)
class Outcome:
    """Demande enregistrée et alertes du planning (rendez-vous déjà prévus ces jours-là)."""

    leave: LeaveRequest
    alerts: list[str] = field(default_factory=list)


def describe(leave: LeaveRequest) -> str:
    """Valeur du journal : identifiants et codes, jamais la remarque ni le motif."""
    return (
        f"employee={leave.employee_id} {leave.kind} "
        f"{leave.start_date:%Y-%m-%d}..{leave.end_date:%Y-%m-%d} {leave.period}"
    )


def when(leave: LeaveRequest) -> str:
    """« du 21.12.2026 au 03.01.2027 » ou « le 21.12.2026 » (D-393)."""
    return period_text(leave.start_date, leave.end_date)


def office_leaves(ids, start: date, end: date) -> list[tuple]:
    """Congés acceptés des personnes qui n'interviennent pas sur le terrain (bureau, Direction)
    et qui touchent ces jours : le planning n'a pas leur absence (relecture de f4 n° 7). Une
    lecture."""
    rows = (
        LeaveRequest.objects.filter(
            employee_id__in=ids,
            employee__is_field_worker=False,
            status=LeaveStatus.ACCEPTED,
            start_date__lte=end,
            end_date__gte=start,
        )
        .order_by("start_date", "pk")
        .values_list("employee_id", "start_date", "end_date", "period", "kind")
    )
    return [(*row, KIND_LABELS[kind]) for *row, kind in rows]


def is_field(user) -> bool:
    """Intervenant (au planning), que le compte soit actif ou non."""
    return bool(user.is_field_worker)


def check_dates(
    start_date: date, end_date: date, *, today: date | None = None, too_long: str = TOO_LONG
) -> None:
    """Dates d'une demande, ou d'une fermeture (``too_long`` dit laquelle), dans les années que
    Fildeau connaît (D-885) ; ``today`` donné : le premier jour ne doit pas être passé."""
    wrong = {"start_date": start_date, "end_date": end_date}
    errors = {name: dates.OUT_OF_RANGE for name, day in wrong.items() if not dates.in_range(day)}
    if errors:
        raise ValidationError(errors)
    if end_date < start_date:
        errors["end_date"] = END_BEFORE_START
    elif (end_date - start_date).days + 1 > MAX_DAYS:
        errors["end_date"] = too_long
    if today is not None and start_date < today:
        errors["start_date"] = PAST
    if errors:
        raise ValidationError(errors)


def check_worked(user, data: dict) -> None:
    """Un congé demandé pour soi prend au moins une demi-journée travaillée (constat R46-11,
    D-842) : un week-end, un jour fermé ou un jour non travaillé est déjà libre, et la demande
    empêcherait d'en faire une autre."""
    start, end, period = data["start_date"], data["end_date"], data["period"]
    closed = holidays.closed_days(start, end).days
    works = schedules.half_days([user.pk], start, end).works(user.pk)
    opened = {
        day.weekday: (
            bool(day.morning_start and day.morning_end),
            bool(day.afternoon_start and day.afternoon_end),
        )
        for day in company_hours()
    }
    day = start
    while day <= end:
        # Du lundi au vendredi comme le solde ; un samedi ou un dimanche si l'entreprise ouvre.
        usual = day.weekday() <= balance.FRIDAY
        morning, afternoon = (True, True) if usual else opened.get(day.weekday(), (False, False))
        half = works(day)
        if day not in closed and (
            (morning and half.morning and period != AppointmentSlot.APRES_MIDI)
            or (afternoon and half.afternoon and period != AppointmentSlot.MATIN)
        ):
            return
        day += timedelta(days=1)
    raise ValidationError(NOT_WORKED)


def _lock_and_check_overlap(employee, start_date: date, end_date: date):
    """Verrouille le compte, puis refuse un chevauchement avec ses demandes en cours."""
    employee = get_user_model().objects.select_for_update().get(pk=employee.pk)
    other = (
        LeaveRequest.objects.filter(
            employee=employee,
            status__in=(LeaveStatus.PENDING, LeaveStatus.ACCEPTED),
            start_date__lte=end_date,
            end_date__gte=start_date,
        )
        .order_by("start_date", "pk")
        .first()
    )
    if other is not None:
        raise ValidationError(OVERLAP.format(when=when(other)))
    return employee


def _after_commit(leave: LeaveRequest, event: str, actor) -> None:
    transaction.on_commit(lambda: notify.notify_leave_decision(leave, event, actor))


def _new(employee, data: dict, *, actor, status: str) -> LeaveRequest:
    leave = LeaveRequest(
        employee=employee,
        kind=data["kind"],
        start_date=data["start_date"],
        end_date=data["end_date"],
        period=data["period"],
        note=data.get("note", ""),
        status=status,
        created_by=actor,
    )
    if status != LeaveStatus.PENDING:
        leave.decided_by, leave.decided_at = actor, timezone.now()
    leave.full_clean(exclude=["absence"])
    return leave


@transaction.atomic
def request_leave(data: dict, *, actor) -> LeaveRequest:
    """Demande de l'employé pour lui-même (FR-007) : en attente, au journal."""
    if not (actor is not None and actor.is_authenticated and actor.is_active):
        raise PermissionDenied
    check_dates(data["start_date"], data["end_date"], today=timezone.localdate())
    check_worked(actor, data)
    employee = _lock_and_check_overlap(actor, data["start_date"], data["end_date"])
    leave = _new(employee, data, actor=actor, status=LeaveStatus.PENDING)
    leave.save()
    record(
        "leave.request",
        actor=actor,
        object_type="leave",
        object_id=leave.pk,
        new_value=describe(leave),
    )
    _after_commit(leave, "request", actor)
    return leave


def _add_absence(leave: LeaveRequest, *, actor) -> list[str]:
    """Absence « Congé » au planning pour un intervenant ; ValidationError si le planning la
    refuse (chevauchement) ou si le compte est désactivé."""
    if not is_field(leave.employee):
        return []
    if not leave.employee.still_here():
        raise ValidationError(INACTIVE)
    added = absences.add_absence(
        worker=leave.employee,
        start_date=leave.start_date,
        end_date=leave.end_date,
        period=leave.period,
        reason=AbsenceReason.CONGE,
        actor=actor,
    )
    leave.absence = added.absence
    return added.alerts


def joined_field(account, *, actor) -> list[str]:
    """« Intervient sur le terrain » vient d'être coché (D-886) : ses congés acceptés, en cours ou à
    venir, n'avaient pas d'absence au planning, elles y entrent. Une absence déjà notée ces jours-là
    n'empêche rien : elle se signale, et l'autre congé passe. Rend ce qu'il faut dire."""
    if not is_field(account) or not account.still_here():
        return []
    found = []
    leaves = (
        LeaveRequest.objects.select_for_update(of=("self",))
        .filter(
            employee=account,
            status=LeaveStatus.ACCEPTED,
            absence__isnull=True,
            end_date__gte=timezone.localdate(),
        )
        .select_related("employee")
        .order_by("start_date", "pk")
    )
    for leave in leaves:
        try:
            found += _add_absence(leave, actor=actor)
        except ValidationError as error:
            reason = " ".join(error.messages)
            found.append(f"Son congé {when(leave)} n'est pas au planning. {reason}")
            continue
        leave.save(update_fields=["absence"])
    return found


@transaction.atomic
def add_leave(employee, data: dict, *, actor) -> Outcome:
    """Saisie directe par la Direction (FR-009) : acceptée d'emblée, absence au planning."""
    check_direction(actor)
    check_dates(data["start_date"], data["end_date"])
    employee = _lock_and_check_overlap(employee, data["start_date"], data["end_date"])
    leave = _new(employee, data, actor=actor, status=LeaveStatus.ACCEPTED)
    alerts = _add_absence(leave, actor=actor)
    leave.save()
    record(
        "leave.add", actor=actor, object_type="leave", object_id=leave.pk, new_value=describe(leave)
    )
    _after_commit(leave, "add", actor)
    return Outcome(leave, alerts)


def _locked(leave_id: int, **filters) -> LeaveRequest:
    """La demande sous verrou (LeaveRequest.DoesNotExist si elle n'existe pas)."""
    return (
        LeaveRequest.objects.select_for_update(of=("self",))
        .select_related("employee")
        .get(pk=leave_id, **filters)
    )


def _decide(leave: LeaveRequest, status: str, *, actor, note: str = "") -> None:
    leave.status = status
    leave.decided_by, leave.decided_at = actor, timezone.now()
    if note:
        leave.decision_note = note
    leave.save()


@transaction.atomic
def accept(leave_id: int, *, actor) -> Outcome:
    """Accepte une demande en attente ; ValidationError si le planning refuse l'absence (la
    demande reste en attente) ou si elle est déjà décidée (FR-010, FR-011)."""
    check_direction(actor)
    leave = _locked(leave_id)
    if leave.status != LeaveStatus.PENDING:
        raise ValidationError(ALREADY_DECIDED)
    alerts = _add_absence(leave, actor=actor)
    _decide(leave, LeaveStatus.ACCEPTED, actor=actor)
    record(
        "leave.accept",
        actor=actor,
        object_type="leave",
        object_id=leave.pk,
        new_value=describe(leave),
    )
    _after_commit(leave, "accept", actor)
    return Outcome(leave, alerts)


@transaction.atomic
def refuse(leave_id: int, *, actor, note: str = "") -> LeaveRequest:
    """Refuse une demande en attente, avec un motif facultatif (jamais au journal)."""
    check_direction(actor)
    leave = _locked(leave_id)
    if leave.status != LeaveStatus.PENDING:
        raise ValidationError(ALREADY_DECIDED)
    _decide(leave, LeaveStatus.REFUSED, actor=actor, note=note.strip()[:200])
    record(
        "leave.refuse",
        actor=actor,
        object_type="leave",
        object_id=leave.pk,
        new_value=describe(leave),
    )
    _after_commit(leave, "refuse", actor)
    return leave


@transaction.atomic
def cancel(leave_id: int, *, actor) -> LeaveRequest:
    """L'employé annule sa demande en attente ; celle d'un autre : DoesNotExist (404)."""
    if not (actor is not None and actor.is_authenticated and actor.is_active):
        raise PermissionDenied
    leave = _locked(leave_id, employee=actor)
    if leave.status != LeaveStatus.PENDING:
        raise ValidationError(ALREADY_DECIDED)
    _decide(leave, LeaveStatus.CANCELLED, actor=actor)
    record(
        "leave.cancel",
        actor=actor,
        object_type="leave",
        object_id=leave.pk,
        new_value=describe(leave),
    )
    _after_commit(leave, "cancel", actor)
    return leave


@transaction.atomic
def withdraw(leave_id: int, *, actor, note: str = "") -> LeaveRequest:
    """Retire un congé accepté (FR-009) ; son absence quitte le planning si elle y est encore. Un
    motif facultatif, lu par la personne comme celui d'un refus, jamais au journal (constat
    R46-6, D-641).

    L'état change d'abord : la garde du planning laisse alors retirer l'absence."""
    check_direction(actor)
    leave = _locked(leave_id)
    if leave.status != LeaveStatus.ACCEPTED:
        raise ValidationError(NOT_ACCEPTED)
    _decide(leave, LeaveStatus.WITHDRAWN, actor=actor, note=note.strip()[:200])
    if leave.absence_id:
        absences.remove_absence(leave.absence_id, actor=actor)
    record(
        "leave.withdraw",
        actor=actor,
        object_type="leave",
        object_id=leave.pk,
        new_value=describe(leave),
    )
    _after_commit(leave, "withdraw", actor)
    return leave


@transaction.atomic
def save_entitlement(employee, year: int, days, carryover, before=0, *, actor) -> bool:
    """Droit annuel, report et « Déjà pris avant Fildeau » d'une année (FR-017, recette P50-6) ;
    faux si rien n'a changé. Le compte est verrouillé : deux saisies simultanées de la même
    année ne créent pas deux lignes. Au journal « droit/report », puis « /avant » s'il y en a."""
    check_direction(actor)
    employee = get_user_model().objects.select_for_update().get(pk=employee.pk)
    row = LeaveEntitlement.objects.filter(employee=employee, year=year).first()
    if (
        row is not None
        and row.days == days
        and row.carryover == carryover
        and row.taken_before == before
    ):
        return False
    old = _entitlement_text(row.days, row.carryover, row.taken_before) if row is not None else ""
    row = row or LeaveEntitlement(employee=employee, year=year)
    row.days, row.carryover, row.taken_before, row.updated_by = days, carryover, before, actor
    row.full_clean()
    row.save()
    record(
        "leave.entitlement",
        actor=actor,
        object_type="account",
        object_id=employee.pk,
        field=str(year),
        old_value=old,
        new_value=_entitlement_text(days, carryover, before),
    )
    return True


def _entitlement_text(days, carryover, before) -> str:
    return f"{days}/{carryover}" + (f"/{before}" if before else "")


def absence_labels(absences) -> dict[int, str]:
    """« Vacances » ou « Congé spécial » pour l'absence d'un congé accepté (E-B1, D-394)."""
    rows = LeaveRequest.objects.filter(
        absence_id__in=[absence.pk for absence in absences], status=LeaveStatus.ACCEPTED
    ).values_list("absence_id", "kind")
    return {absence_id: KIND_LABELS[kind] for absence_id, kind in rows}


def removal_guard(absence) -> None:
    """Garde inscrite au planning : l'absence d'un congé accepté se retire par le congé."""
    if LeaveRequest.objects.filter(absence_id=absence.pk, status=LeaveStatus.ACCEPTED).exists():
        raise ValidationError(LINKED)


def upcoming(today: date, *, days: int = 60):
    """Congés acceptés en cours ou à venir dans les ``days`` prochains jours (page du bureau)."""
    return (
        LeaveRequest.objects.filter(
            status=LeaveStatus.ACCEPTED,
            end_date__gte=today,
            start_date__lte=today + timedelta(days=days),
        )
        .select_related("employee")
        .order_by("start_date", "employee__last_name", "employee__first_name", "pk")
    )


def of_year(year: int):
    """Tous les congés acceptés d'une année (« Toute l'année », E-G8)."""
    return (
        LeaveRequest.objects.filter(
            status=LeaveStatus.ACCEPTED,
            start_date__lte=date(year, 12, 31),
            end_date__gte=date(year, 1, 1),
        )
        .select_related("employee")
        .order_by("start_date", "employee__last_name", "employee__first_name", "pk")
    )


def pending():
    """Demandes à décider, les plus proches d'abord."""
    return (
        LeaveRequest.objects.filter(status=LeaveStatus.PENDING)
        .select_related("employee")
        .order_by("start_date", "created_at", "pk")
    )
