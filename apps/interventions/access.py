"""Droits par objet : toute lecture d'une intervention passe par cette requête filtrée.

Bureau et Direction voient toutes les interventions. Un technicien ne verra que celles qui
lui sont affectées, à partir des affectations de L2 ; en L1, il n'en voit aucune (FR-004).
"""

from .models import Intervention


def interventions_visible_to(user):
    if user.is_authenticated and user.allows("office"):
        return Intervention.objects.all()
    return Intervention.objects.none()
