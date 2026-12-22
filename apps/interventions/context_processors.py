"""Nombres affichés en pastille dans le menu du bureau (look « Noir Premium », D-081).

Calculés seulement si la page les affiche (objets paresseux) et seulement pour le bureau : un
intervenant ne voit jamais ces comptages, et une page sans menu (rapport, export) ne lance
aucune requête. « À planifier » et « À reprogrammer » (lot F5, D-220 : en rouge sur l'entrée
« Interventions » et sur son onglet) viennent d'une seule agrégation, lue à la première
pastille montrée. « À facturer » (G9, D-443) dit le nombre de l'accueil : interventions
« Terminée » de la même agrégation et chantiers terminés sans facture, lus seulement si
l'onglet est montré.
"""

from django.db.models import Count, Q
from django.utils import timezone
from django.utils.functional import SimpleLazyObject

from . import sites
from .access import interventions_visible_to
from .models import Status


def _counts(user) -> dict[str, int]:
    return interventions_visible_to(user).aggregate(
        to_plan=Count("pk", filter=Q(status=Status.A_PLANIFIER)),
        to_reschedule=Count("pk", filter=Q(status=Status.A_POURSUIVRE)),
        to_invoice=Count("pk", filter=Q(status=Status.TERMINEE)),
    )


def _to_invoice(counts) -> int:
    """Comme la tuile « À facturer » de l'accueil (D-131) : interventions et chantiers."""
    finished = sites.provider().office(timezone.localdate(), boxes=False).to_invoice
    return counts["to_invoice"] + finished


def shell(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or not user.is_office:
        return {}
    counts = SimpleLazyObject(lambda: _counts(user))
    return {
        "nav_to_plan": SimpleLazyObject(lambda: counts["to_plan"]),
        "nav_to_reschedule": SimpleLazyObject(lambda: counts["to_reschedule"]),
        "nav_to_invoice": SimpleLazyObject(lambda: _to_invoice(counts)),
    }
