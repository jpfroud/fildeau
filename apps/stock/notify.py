"""Point d'appel unique des notifications du dépôt (research.md R6, contracts/routes.md).

Les services du dépôt appellent, après la validation (``transaction.on_commit``), donc hors de
toute transaction :

- ``taken(Taken(...))`` : une prise, si le réglage « Prévenir la Direction à chaque prise » est
  actif (D-293) ;
- ``cancelled(Cancelled(...))`` : une prise annulée ; la ligne qui l'annonçait le dit, sans
  nouvelle alerte (D-686) ;
- ``low(Low(...))`` : un article qui passe du dessus de son seuil au seuil ou en dessous, ou de 0
  ou plus à moins de 0 sans seuil (FR-024) ; jamais pour un article archivé (revue R7) ;
- ``changed(Changed(...))`` : tout autre changement d'un article (son stock, son seuil, son nom,
  son unité, son archivage) ; la ligne « À racheter » déjà reçue reste vraie (D-687).

Ce qu'une ligne dit d'un article (``alert``) et combien de ses prises sont annulées (``undone``)
se lisent au moment de l'écrire, jamais dans l'événement : deux mouvements au même instant
finissent sur le bon nombre.

Les notifications (spec 004) s'y inscrivent au démarrage par ``register`` : le dépôt ne les
importe pas (tests/test_boundaries.py), comme les entretiens (``apps/maintenance/notify.py``).
Une erreur d'un auditeur est journalisée (son type seulement) et n'est jamais propagée : le
mouvement est déjà enregistré (FR-025).
"""

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from . import display
from .models import Article, Movement

logger = logging.getLogger(__name__)

EVENTS = ("taken", "cancelled", "low", "changed")
_listeners: dict[str, list[Callable]] = {event: [] for event in EVENTS}


@dataclass(frozen=True)
class Taken:
    """Une prise : elle-même (pour retrouver sa ligne si elle est annulée), son auteur (jamais
    prévenu) et le texte composé, sans prix ni adresse."""

    take_id: int
    actor_id: int
    text: str


@dataclass(frozen=True)
class Cancelled:
    """Une prise annulée, et le même texte composé."""

    take_id: int
    text: str


@dataclass(frozen=True)
class Low:
    """Un article qui vient de passer à son seuil, ou sous zéro."""

    article_id: int


@dataclass(frozen=True)
class Changed:
    """Un article qui a changé sans passer à son seuil."""

    article_id: int


@dataclass(frozen=True)
class Alert:
    """Ce que la cloche dit d'un article maintenant, et s'il est à racheter."""

    text: str
    low: bool


def alert(article_id: int) -> Alert | None:
    """L'article tel qu'il est enregistré en ce moment ; rien s'il n'existe pas."""
    article = Article.objects.filter(pk=article_id).first()
    if article is None:
        return None
    low = not article.is_archived and (article.is_negative or article.is_low)
    return Alert(display.alert_text(article), low)


def undone(take_ids) -> int:
    """Combien de ces prises sont annulées en ce moment."""
    return Movement.objects.filter(cancels__in=take_ids).count()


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


def cancelled(event: Cancelled) -> None:
    _call("cancelled", event)


def low(event: Low) -> None:
    _call("low", event)


def changed(event: Changed) -> None:
    _call("changed", event)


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
