"""Point d'appel unique des notifications des heures (lot F6, spec 015, research.md R8).

``corrections`` appelle ``notify_request`` après la validation de chaque transaction qui
enregistre une demande de correction ou sa réponse. Les notifications (dernière couche)
s'y inscrivent au démarrage par ``register`` : cette app ne les importe pas
(tests/test_boundaries.py, TIMESHEET_DOORS).

Événements : ``request`` (la personne demande une correction) et ``answer`` (la Direction
répond). Un retrait ne notifie personne : la demande retirée se lit dans la liste.
"""

import logging
from collections.abc import Callable

logger = logging.getLogger(__name__)

EVENTS = ("request", "answer")
_listeners: list[Callable] = []


def register(listener: Callable) -> Callable:
    """Inscrit un auditeur ``(request, event, actor)`` ; une seule fois par fonction."""
    if listener not in _listeners:
        _listeners.append(listener)
    return listener


def notify_request(request, event: str, actor) -> None:
    """Prévient chaque auditeur. Ne lève jamais : la transaction est déjà validée ; une erreur
    est journalisée (son type seulement) et la demande reste enregistrée."""
    for listener in list(_listeners):
        try:
            listener(request, event, actor)
        except Exception as error:  # la demande est enregistrée : ne rien propager
            logger.error("notification des heures non créée (%s)", type(error).__name__)
