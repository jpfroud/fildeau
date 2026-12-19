"""Bons reçus (spécification 009, D-239) : le bureau est prévenu de chaque réception.

Inscrit au démarrage auprès de ``apps/intake/notify.py``, la seule porte des bons reçus pour les
notifications (tests/test_boundaries.py). Une notification par réception (un dépôt, ou une
relève de la boîte des bons avec tous ses e-mails), pour chaque compte actif du bureau sauf la
personne qui a déposé ; la cloche ouvre « Bons reçus » ; vers l'appareil « Bon reçu » seulement :
ni expéditeur, ni objet, ni nom de fichier (FR-006).
"""

from . import services
from .models import Kind


def received_text(orders, actor) -> str:
    """« Bon déposé par Noé R. », « 3 bons déposés par Noé R. » ; d'une relève : « Bon reçu par
    e-mail », « 3 bons reçus par e-mail », et avec les lignes sans fichier (pièce jointe écartée
    ou absente, FR-005) « Bon reçu par e-mail, à vérifier », « 3 bons reçus par e-mail, dont 1
    à vérifier »."""
    count = len(orders)
    if actor is not None:
        who = services.name_of(actor)
        return f"Bon déposé par {who}" if count == 1 else f"{count} bons déposés par {who}"
    text = "Bon reçu par e-mail" if count == 1 else f"{count} bons reçus par e-mail"
    to_check = sum(1 for order in orders if order.problem and not order.file)
    if to_check == count:
        return f"{text}, à vérifier"
    if to_check:
        return f"{text}, dont {to_check} à vérifier"
    return text


def on_orders_received(orders, actor) -> None:
    if orders:
        services.notify(
            services.office_accounts(),
            Kind.ORDER_RECEIVED,
            actor=actor,
            facts=received_text(orders, actor),
        )
