"""Nombre affiché en pastille dans le menu du bureau (look « Noir Premium », D-081).

Calculé seulement si la page l'affiche (objet paresseux) et seulement pour le bureau : un
intervenant ne voit jamais ces comptages, et une page sans menu (rapport, export) ne lance
aucune requête.
"""

from django.utils.functional import SimpleLazyObject

from .access import interventions_visible_to
from .models import Status


def _to_plan(user) -> int:
    return interventions_visible_to(user).filter(status=Status.A_PLANIFIER).count()


def shell(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or not user.is_office:
        return {}
    return {"nav_to_plan": SimpleLazyObject(lambda: _to_plan(user))}
