"""Nombre de bons à traiter, en pastille du menu « Bons régie / Demandes » (D-097, D-175).

Calculé seulement si la page l'affiche (objet paresseux) et seulement pour le bureau : un
intervenant ne voit jamais ce nombre, et une page sans menu ne lance aucune requête.
"""

from django.utils.functional import SimpleLazyObject

from .models import ReceivedOrder


def shell(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or not user.is_office:
        return {}
    return {"nav_orders": SimpleLazyObject(lambda: ReceivedOrder.objects.to_process().count())}
