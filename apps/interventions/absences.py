"""Absences des intervenants (US3, FR-012 à FR-015, D-075).

Ajout et retrait journalisés, jamais d'effacement ni de modification : une correction est un
retrait suivi d'une nouvelle saisie. Les jours et le moment d'une absence suivent les règles
des rendez-vous (``Absence.span()``, ``overlapping_days``, R6). Les alertes ne bloquent jamais.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core.audit import record

from .access import check_office
from .appointments import SHORT, Appointment, long_date, overlapping_days
from .models import Absence, AbsenceReason, Assignment
from .planning import BUSY

# Liste : les absences en cours, à venir et finies depuis moins de 30 jours (FR-015).
RECENT_DAYS = 30
NOT_A_WORKER = "Choisissez un intervenant."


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


def away_on(day: date) -> dict[int, str]:
    """Motif de l'absence en vigueur ce jour, par intervenant (page « Employés », D-141). Deux
    absences le même jour (matin et après-midi) : le congé l'emporte, sinon la première saisie."""
    found: dict[int, str] = {}
    absences = Absence.objects.filter(
        removed_at__isnull=True, start_date__lte=day, end_date__gte=day
    ).order_by("pk")
    for worker_id, reason in absences.values_list("worker_id", "reason"):
        if worker_id not in found or reason == AbsenceReason.CONGE:
            found[worker_id] = reason
    return found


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
def add_absence(*, worker, start_date, end_date, period, reason, actor) -> Added:
    """Enregistre une absence ; refusée si une autre du même intervenant la chevauche.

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
                f"Une absence de {worker.display_name} couvre déjà ces jours : retirez-la d'abord."
            )
    absence.save()
    record(
        "absence.add",
        actor=actor,
        object_type="absence",
        object_id=absence.pk,
        new_value=describe(absence),
    )
    return Added(absence, _work_alerts(absence))


def _work_alerts(absence: Absence) -> list[str]:
    """Une alerte par intervention planifiée ou en cours de l'intervenant pendant l'absence."""
    span = absence.span()
    assignments = (
        Assignment.objects.filter(
            worker=absence.worker,
            intervention__status__in=BUSY,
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
                f"Attention : {absence.worker.display_name} a la demande "
                f"{assignment.intervention.number} {_days(days)} ({appointment.when()})."
            )
    return alerts


@transaction.atomic
def remove_absence(absence_id: int, *, actor) -> bool:
    """Marque l'absence retirée (qui, quand) ; faux si elle l'était déjà (rien n'est écrit).

    L'absence est relue sous verrou : deux retraits simultanés ne laissent qu'une ligne de
    journal (R7). Absence.DoesNotExist si elle n'existe pas.
    """
    check_office(actor)
    absence = Absence.objects.select_for_update().get(pk=absence_id)
    if absence.is_removed:
        return False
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
    return True


def planning_alerts(intervention) -> list[str]:
    """Après « Planifier » : une alerte par intervenant affecté absent au rendez-vous (R3)."""
    appointment = Appointment.of(intervention)
    if not appointment:
        return []
    absences = (
        in_force(appointment.start_date, appointment.end_date)
        .filter(worker__in=Assignment.objects.filter(intervention=intervention).values("worker"))
        .order_by("worker__last_name", "worker__first_name", "start_date", "pk")
    )
    alerts = []
    for absence in absences:
        days = overlapping_days(appointment, absence.span())
        if days:
            # Tournure neutre : « absence de X », juste pour une intervenante comme un intervenant.
            alerts.append(
                f"Attention : absence de {absence.worker.display_name} "
                f"({absence.get_reason_display().lower()}) {_days(days)} "
                f"({SHORT[absence.period]})."
            )
    return alerts
