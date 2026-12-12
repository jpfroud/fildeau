"""Droits par objet : toute lecture d'une intervention passe par ces requêtes filtrées.

Bureau et Direction voient toutes les interventions. Un intervenant ne voit que celles qui
lui sont affectées, à partir de « Planifiée » et jamais une annulée (FR-004, D-031) ; une
affectation sans date ne lui montre rien.
"""

from django.db.models import Exists, OuterRef

from .models import IN_PLANNING, Assignment, Intervention


def interventions_assigned_to(user):
    """Interventions qu'un intervenant peut ouvrir sur le terrain, même s'il est du bureau."""
    if not (user.is_authenticated and user.allows("field")):
        return Intervention.objects.none()
    assigned = Assignment.objects.filter(intervention=OuterRef("pk"), worker=user)
    return Intervention.objects.filter(Exists(assigned), status__in=IN_PLANNING)


def worker_note(worker) -> str:
    """Pourquoi un intervenant affecté ne voit plus ses interventions ; vide s'il les voit."""
    if not worker.is_active:
        return "compte désactivé"
    if not worker.allows("field"):
        return "n'intervient plus sur le terrain"
    return ""


def interventions_visible_to(user):
    if user.is_authenticated and user.allows("office"):
        return Intervention.objects.all()
    return interventions_assigned_to(user)
