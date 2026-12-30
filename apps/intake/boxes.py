"""Encadré « Bon reçu » de la fiche du bureau (décision 25 du plan commun, D-442), inscrit par
``IntakeConfig.ready()`` : le bon devenu la pièce jointe « Bon de travail » de l'intervention, avec
« Détacher ce bon », là où une erreur de rattachement se voit. Rien pour la fiche du terrain ni
pour qui n'est pas du bureau. Une commande arrivée par un e-mail sans pièce jointe n'a pas
d'encadré : la fiche dit son jour, et « Sans bon reçu » ne la réclame pas (R06-7, D-778).
« Contact avec le client » (D-870) a son encadré à part, pour les mêmes personnes.
"""

from django.urls import reverse

from apps.interventions import extensions
from apps.interventions.extensions import Box, EmailOrder

from . import services
from .models import OrderStatus, Problem, ReceivedOrder

BOX = "intake/_box.html"
CONTACT_BOX = "intake/_contact_box.html"


def detail_boxes(request, intervention, *, for_field: bool = False) -> list[Box]:
    if for_field or not getattr(request.user, "is_office", False):
        return []
    rows = list(
        ReceivedOrder.objects.orders()
        .filter(intervention=intervention, status__in=(OrderStatus.RATTACHE, OrderStatus.DEMANDE))
        .select_related("attachment")
        .order_by("processed_at", "pk")
    )
    orders = [row for row in rows if row.attachment and not row.attachment.removed_at]
    for order in orders:
        order.intervention = intervention  # déjà lue
        order.effects = services.detach_effects(order)
    boxes = [Box(BOX, {"orders": orders})] if orders else []
    # « Contact avec le client » (D-870) : lu sur le bon, même sans fichier ou fichier retiré.
    if reached := [row for row in rows if row.has_contact]:
        boxes.append(Box(CONTACT_BOX, {"orders": reached, "several": len(rows) > 1}))
    return boxes


def _email_orders():
    """Le texte de l'e-mail a tenu lieu de bon (D-449) : aucun autre n'arrivera."""
    return ReceivedOrder.objects.filter(
        status=OrderStatus.DEMANDE, problem=Problem.NO_ATTACHMENT, intervention__isnull=False
    )


def ordered_by_email():
    return _email_orders().values("intervention")


def email_order(intervention) -> EmailOrder | None:
    order = _email_orders().filter(intervention=intervention).order_by("received_at", "pk").first()
    if order is None:
        return None
    return EmailOrder(order.sent_at or order.received_at, reverse("intake:detail", args=[order.pk]))


def register() -> None:
    extensions.register_detail_box(detail_boxes)
    extensions.register_email_orders(ordered_by_email, email_order)
