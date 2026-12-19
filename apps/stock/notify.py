"""Point d'appel unique des notifications du dépôt (research.md R6, contracts/routes.md).

Les services des prises et des inventaires appellent, après la validation
(``transaction.on_commit``), donc hors de toute transaction :

- ``taken(Taken(...))`` : une prise, si le réglage « Prévenir la Direction à chaque prise » est
  actif (D-293) ;
- ``low(Low(...))`` : un article qui passe du dessus de son seuil au seuil ou en dessous, ou de 0
  ou plus à moins de 0 sans seuil (FR-024) ; jamais pour un article archivé (revue R7).

Les notifications (spec 004) s'y inscrivent au démarrage par ``register`` : le dépôt ne les
importe pas (tests/test_boundaries.py), comme les entretiens (``apps/maintenance/notify.py``).
Une erreur d'un auditeur est journalisée (son type seulement) et n'est jamais propagée : le
mouvement est déjà enregistré (FR-025).
"""

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

logger = logging.getLogger(__name__)

EVENTS = ("taken", "low")
_listeners: dict[str, list[Callable]] = {event: [] for event in EVENTS}


@dataclass(frozen=True)
class Taken:
    """Une prise : son auteur (jamais prévenu) et le texte composé, sans prix ni adresse."""

    actor_id: int
    text: str


@dataclass(frozen=True)
class Low:
    """Un article à racheter ou en stock négatif : l'article (que l'alerte ouvre) et le texte."""

    article_id: int
    text: str


def register(event: str, listener: Callable) -> Callable:
    """Inscrit un auditeur pour un événement ; une seule fois par fonction."""
    if event not in _listeners:
        raise ValueError(f"Événement inconnu : {event}")
    if listener not in _listeners[event]:
        _listeners[event].append(listener)
    return listener


def _call(event: str, item) -> None:
    for listener in list(_listeners[event]):
        try:
            listener(item)
        except Exception as error:  # le mouvement est enregistré : ne rien propager
            logger.error("notification du dépôt non créée (%s)", type(error).__name__)


def taken(event: Taken) -> None:
    _call("taken", event)


def low(event: Low) -> None:
    _call("low", event)


@contextmanager
def use(**listeners: list[Callable]) -> Iterator[None]:
    """Remplace les auditeurs le temps d'un bloc (tests) : ``use(taken=[...], low=[...])`` ;
    sans argument, aucun auditeur."""
    unknown = set(listeners) - set(EVENTS)
    if unknown:
        raise ValueError(f"Événement inconnu : {sorted(unknown)}")
    saved = {event: list(found) for event, found in _listeners.items()}
    for event in EVENTS:
        _listeners[event][:] = list(listeners.get(event, ()))
    try:
        yield
    finally:
        for event, previous in saved.items():
            _listeners[event][:] = previous
