"""Absences des intervenants (US3, FR-012 à FR-015, D-075).

Ajout et retrait journalisés, jamais de modification : une correction est un retrait suivi
d'une nouvelle saisie. Seul effacement : la conservation choisie par la Direction
(``purge_ended_before``, D-186), jamais sans elle. Les jours et le moment d'une absence suivent
les règles des rendez-vous (``Absence.span()``, ``overlapping_days``, R6). Les alertes ne
bloquent jamais.

Une absence née d'un congé accepté (lot F4) se retire par le congé : l'app des employés
inscrit une garde (``register_removal_guard``) qui refuse le retrait direct, sans que ce module
l'importe (tests/test_boundaries.py).
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core.audit import record
from apps.core.templatetags.texts import de

from . import closures, extensions, meetings, planned, planning, sites
from .access import check_office
from .appointments import SHORT, Appointment, StepMoment, long_date, overlapping_days
from .models import Absence, AbsenceReason, Assignment
from .planning import name_order

# Liste du planning : les absences en cours, à venir et finies depuis moins de 30 jours (FR-015) ;
# les plus anciennes, sur la page « Absences » de la personne, où elles se retirent aussi (D-429).
RECENT_DAYS = 30
logger = logging.getLogger(__name__)
NOT_A_WORKER = "Choisissez un intervenant."

# Garde de retrait : lève ValidationError (message pour la personne) pour refuser le retrait.
RemovalGuard = Callable[[Absence], None]
_removal_guards: list[RemovalGuard] = []


def register_removal_guard(guard: RemovalGuard) -> RemovalGuard:
    """Appelée au démarrage par l'app des employés (une seule fois par fonction)."""
    if guard not in _removal_guards:
        _removal_guards.append(guard)
    return guard


# Vacances et absences (E-B1, décision 21, D-394) : seules les vacances acceptées sont déduites du
# solde (D-184, D-202) ; l'écran le dit. Un « Congé » noté ici n'est pas déduit ; l'absence d'un
# congé accepté se lit « Vacances » ou « Congé spécial », mot donné par l'app des employés.
CONGE_NOT_COUNTED = "Congé (pas déduit des vacances)"
LeaveLabels = Callable[[list], dict]
_leave_labels: list[LeaveLabels] = []


def register_leave_labels(reader: LeaveLabels) -> LeaveLabels:
    """Appelée au démarrage par l'app des employés (une seule fois par fonction)."""
    if reader not in _leave_labels:
        _leave_labels.append(reader)
    return reader


# Absence notée ou retirée au planning (constat R28-11, D-642) : l'app des notifications inscrit
# son auditeur ``(absence, événement, auteur)`` au démarrage, sans que ce module l'importe. Seules
# les saisies du planning préviennent (``tell``) : l'absence d'un congé a déjà l'alerte du congé.
AbsenceListener = Callable[[Absence, str, object], None]
_absence_listeners: list[AbsenceListener] = []


def register_absence_listener(listener: AbsenceListener) -> AbsenceListener:
    """Appelée au démarrage par l'app des notifications (une seule fois par fonction)."""
    if listener not in _absence_listeners:
        _absence_listeners.append(listener)
    return listener


def _tell(absence: Absence, event: str, actor) -> None:
    """Après la validation ; ne lève jamais : l'absence est enregistrée, une erreur est
    journalisée (son type seulement)."""

    def run():
        for listener in list(_absence_listeners):
            try:
                listener(absence, event, actor)
            except Exception as error:  # l'absence est enregistrée : ne rien propager
                logger.error("alerte d'absence non créée (%s)", type(error).__name__)

    transaction.on_commit(run)


def with_reasons(rows) -> list[Absence]:
    """Absences d'une page, chacune avec son motif en toutes lettres (``reason_label``), si elle
    vient d'un congé accepté (``from_leave`` : elle se retire par lui) et si elle est passée
    (``is_past``)."""
    rows = list(rows)
    today = planning.today()
    from_leave: dict[int, str] = {}
    for reader in _leave_labels:
        from_leave.update(reader(rows))
    for absence in rows:
        absence.from_leave = absence.pk in from_leave
        absence.reason_label = from_leave.get(absence.pk) or (
            CONGE_NOT_COUNTED
            if absence.reason == AbsenceReason.CONGE
            else absence.get_reason_display()
        )
        absence.is_past = absence.end_date < today
    return rows


def describe(absence: Absence) -> str:
    """Valeur du journal : identifiants et codes, aucun nom."""
    return (
        f"worker={absence.worker_id} {absence.start_date:%Y-%m-%d}..{absence.end_date:%Y-%m-%d} "
        f"{absence.period} {absence.reason}"
    )


def _days(days: list[date]) -> str:
    if len(days) == 1:
        return f"le {long_date(days[0])}"
    return f"du {long_date(days[0])} au {long_date(days[-1])}"


def in_force(start: date, end: date):
    """Absences en vigueur qui touchent ces jours, avec leur intervenant."""
    return Absence.objects.filter(
        removed_at__isnull=True, start_date__lte=end, end_date__gte=start
    ).select_related("worker")


def periods_from(day: date):
    """Absences en vigueur ce jour ou plus tard : (intervenant, motif, premier jour, dernier jour,
    moment). De quoi dire l'état du jour d'un employé et jusqu'à quand (D-141, D-421)."""
    return Absence.objects.filter(removed_at__isnull=True, end_date__gte=day).values_list(
        "worker_id", "reason", "start_date", "end_date", "period"
    )


def away_at(day: date, minute: int) -> set[int]:
    """Intervenants absents à cette minute de ce jour (proposition d'une urgence, spec 004,
    FR-017) : le matin couvre le jour jusqu'à 12 h, l'après-midi à partir de 12 h, comme les
    rendez-vous (``appointments.SLOT_MINUTES``) ; seul endroit qui le dit pour une heure."""
    found: set[int] = set()
    for absence in in_force(day, day):
        first, last = absence.span().minutes()
        if first <= minute < last:
            found.add(absence.worker_id)
    return found


def shown(today: date) -> list[Absence]:
    """La page « Absences » : celles du terrain et, depuis le constat R46-8 (D-842), les congés
    acceptés du bureau et de la Direction, qui n'ont pas d'absence au planning."""
    rows = with_reasons(recent(today))
    office = {
        person.pk: person
        for person in get_user_model().objects.staff().filter(is_field_worker=False)
    }
    start = today - timedelta(days=RECENT_DAYS - 1)
    for person, first, last, period, label in extensions.office_leaves(office, start, date.max):
        absence = Absence(
            worker=office[person],
            start_date=first,
            end_date=last,
            period=period,
            reason=AbsenceReason.CONGE,
        )
        absence.from_leave, absence.reason_label = True, label
        absence.is_past = last < today
        rows.append(absence)
    rows.sort(key=lambda row: (row.start_date, name_order(row.worker)))
    planned.mark_busy(rows, today=today)
    return rows


def to_move(absence: Absence, count: int) -> str:
    """Un seul avis après la saisie ; chaque travail se lit dans la liste, avec son lien, tant
    qu'il n'est pas déplacé (constats R28-13 et R28-14)."""
    what = "un travail prévu" if count == 1 else f"{count}\u00a0travaux prévus"
    where = "il se lit" if count == 1 else "ils se lisent"
    return (
        f"Attention : {absence.worker.display_name} a {what} ces jours-là, à déplacer\u00a0: "
        f"{where} sous l'absence."
    )


def recent(today: date):
    """Absences de la page « Absences » : par premier jour, puis par nom."""
    return (
        Absence.objects.filter(
            removed_at__isnull=True, end_date__gt=today - timedelta(days=RECENT_DAYS)
        )
        .select_related("worker")
        .order_by("start_date", "worker__last_name", "worker__first_name", "pk")
    )


@dataclass(frozen=True)
class Added:
    absence: Absence
    alerts: list[str] = field(default_factory=list)


@transaction.atomic
def add_absence(*, worker, start_date, end_date, period, reason, actor, tell=False) -> Added:
    """Enregistre une absence ; refusée si une autre du même intervenant la chevauche. ``tell`` :
    la personne est prévenue après la validation (saisie du planning, D-642).

    La ligne du compte de l'intervenant est verrouillée : deux saisies simultanées qui se
    chevauchent ne passent jamais toutes les deux (FR-013).
    """
    check_office(actor)
    worker = get_user_model().objects.select_for_update().get(pk=worker.pk)
    if not worker.allows("field"):
        raise ValidationError(NOT_A_WORKER)
    absence = Absence(
        worker=worker,
        start_date=start_date,
        end_date=end_date,
        period=period,
        reason=reason,
        created_by=actor,
    )
    absence.full_clean()
    span = absence.span()
    for other in in_force(start_date, end_date).filter(worker=worker):
        if overlapping_days(span, other.span()):
            raise ValidationError(
                f"Une absence {de(worker.display_name)} couvre déjà ces jours : retirez-la d'abord."
            )
    absence.save()
    record(
        "absence.add",
        actor=actor,
        object_type="absence",
        object_id=absence.pk,
        new_value=describe(absence),
    )
    if tell:
        _tell(absence, "add", actor)
    return Added(absence, _work_alerts(absence))


def _work_alerts(absence: Absence) -> list[str]:
    """Une alerte par intervention planifiée ou en cours de l'intervenant pendant l'absence, puis
    par rendez-vous simple qu'elle recouvre (relecture de f4 n° 8)."""
    span = absence.span()
    assignments = (
        Assignment.objects.filter(
            worker=absence.worker,
            intervention__status__in=planning.BUSY,
            intervention__appointment_start_date__lte=absence.end_date,
            intervention__appointment_end_date__gte=absence.start_date,
        )
        .select_related("intervention")
        .order_by("intervention__appointment_start_date", "intervention__number")
    )
    alerts = []
    for assignment in assignments:
        appointment = Appointment.of(assignment.intervention)
        days = overlapping_days(span, appointment)
        if days:
            alerts.append(
                f"Attention : {absence.worker.display_name} a l'intervention "
                f"{assignment.intervention.number} {_days(days)} ({appointment.when()})."
            )
    # Recette R28-7 et R46-1 (D-648) : ses étapes de chantier, comme ses interventions.
    for work in planned.site_steps(absence.worker, absence.start_date, absence.end_date):
        alerts.append(
            f"Attention : {absence.worker.display_name} est dans l'équipe de {work.label} "
            f"{_days(list(work.days))}."
        )
    return alerts + meetings.meeting_alerts(span, {absence.worker_id: absence.worker.display_name})


@transaction.atomic
def remove_absence(absence_id: int, *, actor, tell=False) -> bool:
    """Marque l'absence retirée (qui, quand) ; faux si elle l'était déjà (rien n'est écrit) ;
    ``tell`` : la personne est prévenue après la validation (retrait du planning, D-642).

    L'absence est relue sous verrou : deux retraits simultanés ne laissent qu'une ligne de
    journal (R7). Absence.DoesNotExist si elle n'existe pas ; ValidationError si une garde
    refuse (absence d'un congé accepté : elle se retire par le congé).
    """
    check_office(actor)
    absence = Absence.objects.select_for_update().get(pk=absence_id)
    if absence.is_removed:
        return False
    for guard in _removal_guards:
        guard(absence)
    absence.removed_at = timezone.now()
    absence.removed_by = actor
    absence.save(update_fields=["removed_at", "removed_by"])
    record(
        "absence.remove",
        actor=actor,
        object_type="absence",
        object_id=absence.pk,
        old_value=describe(absence),
    )
    if tell:
        _tell(absence, "remove", actor)
    return True


def ended_before(cutoff: date):
    """Absences (retirées ou non) dont le dernier jour est avant ``cutoff`` : ce que la
    conservation efface, et ce que sa page annonce avant (D-711)."""
    return Absence.objects.filter(end_date__lt=cutoff)


def purge_ended_before(cutoff: date) -> int:
    """Efface les absences finies avant ``cutoff`` ; rend leur nombre. Seulement pour la
    conservation choisie par la Direction (D-075, D-186) : l'appelant tient sa propre
    transaction et note le nombre au journal."""
    _, deleted = ended_before(cutoff).delete()
    return deleted.get(Absence._meta.label, 0)


def _closed_alerts(appointment, closed: closures.ClosedDays) -> list[str]:
    """Une alerte par jour fermé du rendez-vous (jour férié observé ou fermeture, lot F4)."""
    return [
        f"Attention : le {long_date(day)} est fermé ({name})."
        for day, name in sorted(closed.days.items())
        if appointment.start_date <= day <= appointment.end_date
    ]


def _site_alerts(appointment, workers: set[int], closed: closures.ClosedDays) -> list[str]:
    """Une alerte par intervenant affecté et par étape de chantier de son équipe qui occupe un
    jour du rendez-vous (lot F5, D-275) : ses jours ouvrés seulement (D-271), et seulement ceux
    où le moment de l'étape chevauche le créneau du rendez-vous, l'un et l'autre lus avec la
    même séparation du matin (spec 024, FR-024, R3) ; le texte dit le moment : « (étape
    « Gros œuvre », le matin) »."""
    start, end = appointment.start_date, appointment.end_date
    found = [
        span
        for span in sites.provider().spans(start, end, today=timezone.localdate())
        if span.worker_id in workers
    ]
    if not found:
        return []
    occupied = planning.opening(start, end, closed.days)
    booked = StepMoment(appointment.slot, appointment.start_time, appointment.end_time)
    alerts = []
    for span in sorted(found, key=lambda span: (planning.name_order(span.worker), span.start)):
        days = [
            day
            for day in occupied.site_days(span.start, span.end, span.moment)
            if _overlap(span.moment, booked, occupied.hours_of(day))
        ]
        if days:
            moment = f", {span.moment.in_a_sentence}" if not span.moment.all_day else ""
            alerts.append(
                f"Attention : {span.worker.display_name} est sur le chantier {span.number} "
                f"{span.worksite} (étape « {span.step} »{moment}) {_days(days)}."
            )
    return alerts


def _overlap(step, booked, day_hours) -> bool:
    """Le moment d'une étape et le créneau d'un rendez-vous se chevauchent-ils ce jour-là ? Sans
    heure précise, l'étape s'arrête à la fin de la journée de l'entreprise : un rendez-vous du
    soir n'avertit pas (recette R15-1, D-812)."""
    step_start, step_end = step.window(day_hours)
    if not step.precise and day_hours and day_hours.ranges():
        step_end = min(step_end, max(end for _, end in day_hours.ranges()))
    booked_start, booked_end = booked.window(day_hours)
    return max(step_start, booked_start) < min(step_end, booked_end)


def planning_alerts(intervention) -> list[str]:
    """Après « Planifier » : une alerte par jour fermé du rendez-vous (lot F4), puis par
    intervenant affecté absent au rendez-vous (R3), puis par intervenant affecté à un rendez-vous
    simple au même moment (spécification 025, R5), puis par intervenant affecté sur un chantier
    ces jours-là (lot F5, D-275). Aucune ne bloque."""
    appointment = Appointment.of(intervention)
    if not appointment:
        return []
    closed = closures.closed_days(appointment.start_date, appointment.end_date)
    alerts = _closed_alerts(appointment, closed)
    assigned = Assignment.objects.filter(intervention=intervention).select_related("worker")
    names = {assignment.worker_id: assignment.worker.display_name for assignment in assigned}
    workers = set(names)
    absences = (
        in_force(appointment.start_date, appointment.end_date)
        .filter(worker__in=workers)
        .order_by("worker__last_name", "worker__first_name", "start_date", "pk")
    )
    for absence in absences:
        days = overlapping_days(appointment, absence.span())
        if days:
            # Tournure neutre : « absence de X », juste pour une intervenante comme un intervenant ;
            # le motif reste dans « Absences », la fiche de l'employé et la vue du jour (D-771).
            alerts.append(
                f"Attention : absence {de(absence.worker.display_name)} {_days(days)} "
                f"({SHORT[absence.period]})."
            )
    alerts += meetings.meeting_alerts(appointment, names)
    return alerts + _site_alerts(appointment, workers, closed)
