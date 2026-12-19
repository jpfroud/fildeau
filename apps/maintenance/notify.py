"""Point d'appel unique des notifications des entretiens périodiques (research.md R8).

``generate.run`` appelle, en fin de passage et hors de toute transaction :

- ``requests_created(interventions)`` : les demandes créées par ce passage (une notification
  par passage, même pour plusieurs demandes) ;
- ``requests_failed(rules)`` : les entretiens dont une échéance vient d'échouer pour la première
  fois (une seule fois par échéance, FR-018).

Les notifications (spec 004) s'y inscrivent au démarrage par ``register`` : cette app ne les
importe pas (tests/test_boundaries.py), comme les bons reçus (``apps/intake/notify.py``). Une
erreur d'un auditeur est journalisée (son type seulement) et n'annule jamais une demande : elles
sont déjà enregistrées.
"""

import logging
from collections.abc import Callable

logger = logging.getLogger(__name__)

EVENTS = ("requests_created", "requests_failed")
_listeners: dict[str, list[Callable]] = {event: [] for event in EVENTS}


def register(event: str, listener: Callable) -> Callable:
    """Inscrit un auditeur pour un événement ; une seule fois par fonction."""
    if event not in _listeners:
        raise ValueError(f"Événement inconnu : {event}")
    if listener not in _listeners[event]:
        _listeners[event].append(listener)
    return listener


def _call(event: str, items) -> None:
    items = list(items)
    if not items:
        return
    for listener in list(_listeners[event]):
        try:
            listener(items)
        except Exception as error:  # les demandes sont enregistrées : ne rien propager
            logger.error("notification d'entretien non créée (%s)", type(error).__name__)


def requests_created(interventions) -> None:
    _call("requests_created", interventions)


def requests_failed(rules) -> None:
    _call("requests_failed", rules)
