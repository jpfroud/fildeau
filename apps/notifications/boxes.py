"""Encadrés des urgences sur les pages du planning (D-214), inscrits dans ``extensions``.

- Fiche du bureau : état de l'urgence ouverte, renvoi ou retrait, « Envoyer en urgence ».
- Fiche du technicien : l'urgence qui lui est envoyée, ses réponses.
- En tête de « Mon planning » et de l'accueil du téléphone (``intervention`` vide) : les
  urgences qui attendent sa réponse, propositions comprises (FR-026).
- En haut de l'accueil du téléphone de qui intervient : l'appareil qui ne reçoit pas les alertes
  (constat R48-5, D-644).

Les gabarits du planning ne nomment aucune route de cette app (tests/test_boundaries.py).
"""

from django.utils import timezone

from apps.interventions.appointments import Appointment
from apps.interventions.extensions import Box
from apps.interventions.services import PLANNABLE
from apps.interventions.text import moment_label

from . import push, services, urgent
from .models import Mode, State, UrgentDispatch

OFFICE_BOX = "notifications/boxes/office.html"
FIELD_BOX = "notifications/boxes/field.html"
WAITING_BOX = "notifications/boxes/waiting.html"
REMINDER_BOX = "notifications/boxes/reminder.html"


def _office(intervention) -> list[Box]:
    # Terminée ou annulée : plus d'état ni de renvoi, même avant la tâche de la minute (R16-4).
    dispatch = urgent.open_dispatch(intervention) if intervention.status in PLANNABLE else None
    can_send = intervention.status in urgent.DESIGNATED_STATUSES
    if dispatch is None and not can_send:
        return []
    state = urgent.state_of(dispatch, intervention.status, timezone.now()) if dispatch else None
    return [
        Box(
            OFFICE_BOX,
            {
                "intervention": intervention,
                "dispatch": dispatch,
                "state": state,
                "can_send": can_send,
                "can_resend": dispatch is not None and urgent.can_answer(dispatch),
                "recipients": dispatch.recipients.count() if dispatch else 0,
                # En attente d'une réponse : qui ne sera pas averti (constat R16-2).
                "unreached": (
                    urgent.unreached_text(
                        dispatch.recipients.order_by("last_name", "first_name", "pk")
                    )
                    if dispatch and dispatch.state in (State.SENT, State.PROPOSED)
                    else ""
                ),
            },
        )
    ]


def _starts(dispatch, intervention) -> str:
    """« aujourd'hui à 10:00 », ou son jour si ce n'est plus aujourd'hui ; vide quand le bureau a
    déplacé l'intervention depuis l'envoi : son rendez-vous est au-dessus (D-901)."""
    if dispatch.starts_at is None:
        return ""
    day = timezone.localdate(dispatch.starts_at)
    if not Appointment.of(intervention).covers(day):
        return ""
    label = moment_label(dispatch.starts_at)
    return f"aujourd'hui {label}" if day == timezone.localdate() else label


def _field(user, intervention) -> list[Box]:
    if intervention.status not in PLANNABLE:
        return []
    dispatch = urgent.open_dispatch(intervention)
    if dispatch is None or dispatch.mode != Mode.DESIGNATED or dispatch.worker_id != user.pk:
        return []
    return [Box(FIELD_BOX, {"dispatch": dispatch, "starts": _starts(dispatch, intervention)})]


def waiting_for(user) -> list[UrgentDispatch]:
    """Urgences qui attendent la réponse de cette personne : envoyée à elle, ou proposée."""
    designated = UrgentDispatch.objects.filter(mode=Mode.DESIGNATED, state=State.SENT, worker=user)
    offered = UrgentDispatch.objects.filter(mode=Mode.TEAM, state=State.PROPOSED, recipients=user)
    found = (
        (designated | offered)
        .filter(intervention__status__in=PLANNABLE)
        .distinct()
        .select_related("intervention__location__building")
    )
    return list(found.order_by("-sent_at", "-pk"))


def detail_boxes(request, intervention, *, for_field: bool = False) -> list[Box]:
    user = request.user
    if intervention is None:
        if not (for_field and user.allows("field")):
            return []
        waiting = waiting_for(user)
        return [Box(WAITING_BOX, {"dispatches": waiting})] if waiting else []
    if for_field:
        return _field(user, intervention)
    if user.allows("office"):
        return _office(intervention)
    return []


def reminder_boxes(request) -> list[Box]:
    """« Les alertes n'arrivent pas sur ce téléphone » (constat R48-5, D-644) : une ligne cachée que
    devices.js montre après avoir reconnu l'appareil ; rien tant que le serveur ne peut pas envoyer
    d'alertes, ni pour qui n'intervient pas."""
    if not request.user.allows("field") or push.keys() is None:
        return []
    return [Box(REMINDER_BOX, {"endpoints": services.device_digests(request.user)})]
