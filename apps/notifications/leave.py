"""Notifications des congés (D-188, D-215) : auditeur inscrit dans ``staff.notify`` ; et des
absences notées au planning (constat R28-11, D-642), inscrit dans ``interventions.absences``.

Demande et annulation par l'employé → la Direction active ; saisie directe, acceptation, refus
et retrait par la Direction → l'employé ; jamais l'auteur du geste (FR-009). La cloche donne
le prénom et l'initiale de l'employé (pour la Direction) et les dates ; jamais la remarque ni
le motif. Appelé après la validation : ``services.notify`` crée les lignes dans sa propre
transaction. Une absence notée pour un jour à venir réutilise la sorte « Congé » : « Votre absence
est ajoutée : le 05.01.2027 (matin) », jamais le motif, rien pour un jour passé ni pour l'absence
née d'un congé (son alerte suffit) ; le lien ouvre la semaine de ce jour.
"""

from django.utils import timezone

from apps.interventions.appointments import AppointmentSlot

from . import services
from .models import Kind

PERIODS = {AppointmentSlot.MATIN: " (matin)", AppointmentSlot.APRES_MIDI: " (après-midi)"}
# La cloche dit que c'est le vôtre : la Direction lit aussi les congés des autres (R60-12, D-848).
DECISIONS = {
    "add": "Un congé vous a été ajouté",
    "accept": "Votre congé est accepté",
    "refuse": "Votre congé est refusé",
    "withdraw": "Votre congé est retiré",
}
ABSENCE_EVENTS = {"add": "Votre absence est ajoutée", "remove": "Votre absence est retirée"}


def dates(leave) -> str:
    """« le 21.12.2026 (matin) » ou « du 21.12.2026 au 24.12.2026 »."""
    period = PERIODS.get(leave.period, "")
    if leave.start_date == leave.end_date:
        return f"le {leave.start_date:%d.%m.%Y}{period}"
    return f"du {leave.start_date:%d.%m.%Y} au {leave.end_date:%d.%m.%Y}{period}"


def on_leave_event(leave, event: str, actor) -> None:
    if event in ("request", "cancel"):
        kind = Kind.LEAVE_REQUEST if event == "request" else Kind.LEAVE_CANCELLED
        who = services.name_of(leave.employee)
        services.notify(
            services.direction_accounts(),
            kind,
            actor=actor,
            leave=leave,
            facts=f" : {who}, {dates(leave)}",
        )
    elif event in DECISIONS:
        services.notify(
            [leave.employee],
            Kind.LEAVE_DECISION,
            actor=actor,
            leave=leave,
            facts=f"{DECISIONS[event]} : {dates(leave)}",
        )


def on_absence_event(absence, event: str, actor) -> None:
    """Absence notée ou retirée au planning : la personne, sauf l'auteur du geste, tant qu'il
    en reste un jour à venir ; ``hours_day`` garde le premier de ces jours pour le lien."""
    today = timezone.localdate()
    if event not in ABSENCE_EVENTS or absence.end_date < today:
        return
    services.notify(
        [absence.worker],
        Kind.LEAVE_DECISION,
        actor=actor,
        hours_day=max(absence.start_date, today),
        facts=f"{ABSENCE_EVENTS[event]} : {dates(absence)}",
    )
