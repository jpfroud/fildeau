"""Bons reçus (spécification 009, D-239) : le bureau est prévenu de chaque réception.

Inscrit au démarrage auprès de ``apps/intake/notify.py``, la seule porte des bons reçus pour les
notifications (tests/test_boundaries.py). Une notification par réception (un dépôt, ou un
e-mail de la boîte des bons), pour chaque compte actif du bureau sauf la personne qui a déposé ;
la cloche ouvre « Bons reçus » ; vers l'appareil « Bon reçu » seulement : ni expéditeur, ni
objet, ni nom de fichier (FR-006).
"""

from . import services
from .models import Kind


def received_text(orders, actor) -> str:
    """« Bon reçu par e-mail », « 3 bons déposés par Noé R. », « Bon reçu par e-mail, à
    vérifier » (e-mail sans pièce jointe utilisable : une ligne sans fichier, FR-005)."""
    count = len(orders)
    if actor is not None:
        who = services.name_of(actor)
        return f"Bon déposé par {who}" if count == 1 else f"{count} bons déposés par {who}"
    if all(order.problem and not order.file for order in orders):
        return "Bon reçu par e-mail, à vérifier"
    return "Bon reçu par e-mail" if count == 1 else f"{count} bons reçus par e-mail"


def on_orders_received(orders, actor) -> None:
    if orders:
        services.notify(
            services.office_accounts(),
            Kind.ORDER_RECEIVED,
            actor=actor,
            facts=received_text(orders, actor),
        )
