"""Point d'appel des groupes de discussion (D-231, research.md R9).

``chat`` annonce ses événements sans savoir qui écoute : les notifications (spec 004)
s'inscrivent au démarrage par ``register`` ; cette app ne les importe pas
(tests/test_boundaries.py). Les appels sont faits **dans la transaction** de l'écriture : un
auditeur qui lève fait échouer l'écriture (pas de message sans sa notification). Sans
auditeur, ``chat`` marche seul.

Événements :

- ``message_posted(message, recipients, actor)`` : ``recipients``, membres à prévenir, déjà
  choisis par ``chat`` (comptes actifs, ni l'auteur, ni les notifications coupées, ni les
  personnes qui ont la conversation ouverte) ;
- ``member_added(group, user, actor)`` ;
- ``group_read(group, user)`` : la personne lit la conversation (ouverture, rafraîchissement
  d'une page utilisée), appelé avant la lecture des messages.
"""

import contextlib
from collections.abc import Callable, Iterator

EVENTS = ("message_posted", "member_added", "group_read")
_listeners: dict[str, list[Callable]] = {event: [] for event in EVENTS}


def register(event: str, listener: Callable) -> Callable:
    """Inscrit un auditeur pour un événement ; une seule fois par fonction."""
    if event not in _listeners:
        raise ValueError(f"Événement inconnu : {event}")
    if listener not in _listeners[event]:
        _listeners[event].append(listener)
    return listener


def _call(event: str, *args) -> None:
    for listener in list(_listeners[event]):
        listener(*args)


def message_posted(message, recipients, actor) -> None:
    _call("message_posted", message, list(recipients), actor)


def member_added(group, user, actor) -> None:
    _call("member_added", group, user, actor)


def group_read(group, user) -> None:
    _call("group_read", group, user)


@contextlib.contextmanager
def isolated(**listeners: Callable) -> Iterator[None]:
    """Pour les tests : seuls ces auditeurs (un par événement nommé) écoutent le temps du bloc."""
    saved = {event: list(found) for event, found in _listeners.items()}
    try:
        for event in EVENTS:
            _listeners[event].clear()
        for event, listener in listeners.items():
            register(event, listener)
        yield
    finally:
        for event, found in saved.items():
            _listeners[event][:] = found
