"""Droits par objet : toute lecture d'une intervention passe par ces requêtes filtrées.

Bureau et Direction voient toutes les interventions. Un intervenant ne voit que celles qui
lui sont affectées, à partir de « Planifiée » et jamais une annulée (FR-004, D-031) ; une
affectation sans date ne lui montre rien.
"""

from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef

from .models import IN_PLANNING, Assignment, Intervention


def check_office(actor) -> None:
    """Le service refuse lui-même tout compte qui n'est pas du bureau (FR-005, D-044)."""
    if not (actor is not None and actor.is_authenticated and actor.allows("office")):
        raise PermissionDenied


def interventions_assigned_to(user):
    """Interventions qu'un intervenant peut ouvrir sur le terrain, même s'il est du bureau."""
    if not (user.is_authenticated and user.allows("field")):
        return Intervention.objects.none()
    assigned = Assignment.objects.filter(intervention=OuterRef("pk"), worker=user)
    return Intervention.objects.filter(Exists(assigned), status__in=IN_PLANNING)


# Note d'une personne du bureau ou de la Direction dans le planning (spécification 025).
OFFICE_NOTES = {"bureau": "bureau", "direction": "Direction"}


def worker_note(worker) -> str:
    """Pourquoi un intervenant affecté ne voit plus ses interventions ; vide s'il les voit. Un
    sous-traitant (lot F11, FR-029) : son entreprise, lue avec son compte. Une personne du bureau
    ou de la Direction (spécification 025, D-528 : elle peut avoir un rendez-vous) : son rôle,
    jamais « n'intervient plus sur le terrain », qu'elle n'a peut-être jamais fait."""
    if not worker.is_active:
        return "compte désactivé"
    if worker.is_subcontractor:
        return worker.company.name if worker.company_id else ""
    if worker.has_left:
        return "compte désactivé"
    if not worker.allows("field"):
        return OFFICE_NOTES.get(worker.role, "n'intervient plus sur le terrain")
    return ""


def interventions_visible_to(user):
    if user.is_authenticated and user.allows("office"):
        return Intervention.objects.all()
    return interventions_assigned_to(user)
