"""Point d'appel unique des notifications de congé (D-188, FR-024).

``leave`` appelle ``notify_leave_decision`` après la validation de chaque transaction qui
enregistre une demande, une décision, une annulation ou un retrait. Les notifications (lot F2,
D-215) s'y inscrivent au démarrage par ``register`` : cette app ne les importe pas
(tests/test_boundaries.py), et les règles des congés ne changent pas.

Événements : ``request`` (demande de l'employé), ``add`` (saisie directe par la Direction),
``accept``, ``refuse``, ``cancel`` (l'employé annule), ``withdraw`` (la Direction retire).
"""

import logging
from collections.abc import Callable

logger = logging.getLogger(__name__)

EVENTS = ("request", "add", "accept", "refuse", "cancel", "withdraw")
_listeners: list[Callable] = []


def register(listener: Callable) -> Callable:
    """Inscrit un auditeur ``(leave, event, actor)`` ; une seule fois par fonction."""
    if listener not in _listeners:
        _listeners.append(listener)
    return listener


def notify_leave_decision(leave, event: str, actor) -> None:
    """Prévient chaque auditeur. Ne lève jamais : la transaction est déjà validée ; une erreur
    est journalisée (son type seulement) et le congé reste enregistré."""
    for listener in list(_listeners):
        try:
            listener(leave, event, actor)
        except Exception as error:  # le congé est enregistré : ne rien propager
            logger.error("notification de congé non créée (%s)", type(error).__name__)
