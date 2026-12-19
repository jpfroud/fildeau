"""Notifications des congés (D-188, D-215) : auditeur inscrit dans ``staff.notify``.

Demande et annulation par l'employé → la Direction active ; saisie directe, acceptation, refus
et retrait par la Direction → l'employé ; jamais l'auteur du geste (FR-009). La cloche donne
le prénom et l'initiale de l'employé (pour la Direction) et les dates ; jamais la remarque ni
le motif. Appelé après la validation : ``services.notify`` crée les lignes dans sa propre
transaction.
"""

from apps.interventions.appointments import AppointmentSlot

from . import services
from .models import Kind

PERIODS = {AppointmentSlot.MATIN: " (matin)", AppointmentSlot.APRES_MIDI: " (après-midi)"}
DECISIONS = {
    "add": "ajouté",
    "accept": "accepté",
    "refuse": "refusé",
    "withdraw": "retiré",
}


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
            facts=f" {DECISIONS[event]} : {dates(leave)}",
        )
