"""Point d'appel unique des notifications des bons reçus (D-239, spécification 009).

``services.announce`` appelle ``orders_received`` après la validation de chaque réception : un
dépôt du bureau, ou une relève de la boîte des bons avec tous ses e-mails (bons et lignes
« à vérifier » sans fichier), une fois.
Les notifications (spec 004) s'y inscrivent au démarrage par ``register`` : cette app ne les
importe pas (tests/test_boundaries.py), comme les congés (``apps/staff/notify.py``, D-188).
"""

import logging
from collections.abc import Callable

logger = logging.getLogger(__name__)

_listeners: list[Callable] = []


def register(listener: Callable) -> Callable:
    """Inscrit un auditeur ``(orders, actor)`` ; une seule fois par fonction. ``actor`` : la
    personne qui a déposé, ``None`` pour un e-mail."""
    if listener not in _listeners:
        _listeners.append(listener)
    return listener


def orders_received(orders, actor) -> None:
    """Prévient chaque auditeur. Ne lève jamais : les bons sont déjà enregistrés ; une erreur
    est journalisée (son type seulement) et les bons restent à traiter."""
    for listener in list(_listeners):
        try:
            listener(list(orders), actor)
        except Exception as error:  # les bons sont enregistrés : ne rien propager
            logger.error("notification de bon reçu non créée (%s)", type(error).__name__)
