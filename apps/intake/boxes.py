"""Encadré « Bon reçu » de la fiche du bureau (décision 25 du plan commun, D-442), inscrit par
``IntakeConfig.ready()`` : le bon devenu la pièce jointe « Bon de travail » de l'intervention, avec
« Détacher ce bon », là où une erreur de rattachement se voit. Rien pour la fiche du terrain ni
pour qui n'est pas du bureau.
"""

from apps.interventions import extensions
from apps.interventions.extensions import Box

from . import services
from .models import OrderStatus, ReceivedOrder

BOX = "intake/_box.html"


def detail_boxes(request, intervention, *, for_field: bool = False) -> list[Box]:
    if for_field or not getattr(request.user, "is_office", False):
        return []
    orders = list(
        ReceivedOrder.objects.orders()
        .filter(
            intervention=intervention,
            status__in=(OrderStatus.RATTACHE, OrderStatus.DEMANDE),
            attachment__removed_at__isnull=True,
        )
        .exclude(attachment=None)
        .order_by("processed_at", "pk")
    )
    for order in orders:
        order.intervention = intervention  # déjà lue
        order.effects = services.detach_effects(order)
    return [Box(BOX, {"orders": orders})] if orders else []


def register() -> None:
    extensions.register_detail_box(detail_boxes)
