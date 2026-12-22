"""Porte unique des heures vers les notifications (lot F6, spec 015, research.md R8 ; lot L6).

Les notifications (dernière couche) s'y inscrivent au démarrage : cette app ne les importe pas
(tests/test_boundaries.py, TIMESHEET_DOORS). Deux sortes d'annonces :

- ``notify_request`` : une demande de correction (``request``) ou sa réponse (``answer``) ;
  ``corrections`` l'appelle après la validation de sa transaction. Un retrait ne notifie
  personne : la demande retirée se lit dans la liste.
- ``hours_changed``, ``overtime_changed`` et ``week_reopened`` : le bureau a changé les heures de
  quelqu'un ou rouvert sa semaine (D-543, FR-041). Appelées dans la transaction du geste : rien ne
  part s'il est refusé ou annulé, par exemple dans une semaine validée. Jamais pour ses propres
  heures.
"""

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date

from django.db import transaction

from apps.interventions import timekeeping
from apps.interventions.planning import week_label

logger = logging.getLogger(__name__)

EVENTS = ("request", "answer")
WORDS = {
    timekeeping.ADDED: "ajoutées",
    timekeeping.CORRECTED: "corrigées",
    timekeeping.REMOVED: "retirées",
}
_listeners: list[Callable] = []
_change_listeners: list[Callable] = []


@dataclass(frozen=True)
class HoursChange:
    """Un changement des heures d'une personne par le bureau : ce qui se lit à la cloche, et le
    jour dont « Mes heures » ouvre la semaine."""

    worker_id: int
    day: date
    text: str


def register(listener: Callable) -> Callable:
    """Inscrit un auditeur ``(request, event, actor)`` ; une seule fois par fonction."""
    if listener not in _listeners:
        _listeners.append(listener)
    return listener


def register_changes(listener: Callable) -> Callable:
    """Inscrit un auditeur ``(change, actor)`` ; une seule fois par fonction."""
    if listener not in _change_listeners:
        _change_listeners.append(listener)
    return listener


def _tell(listeners: list[Callable], *said) -> None:
    """Prévient chaque auditeur. Ne lève jamais : la transaction est déjà validée ; une erreur
    est journalisée (son type seulement) et le geste reste enregistré."""
    for listener in list(listeners):
        try:
            listener(*said)
        except Exception as error:  # le geste est enregistré : ne rien propager
            logger.error("notification des heures non créée (%s)", type(error).__name__)


def notify_request(request, event: str, actor) -> None:
    _tell(_listeners, request, event, actor)


def _changed(change: HoursChange, actor) -> None:
    if change.worker_id != actor.pk:
        transaction.on_commit(lambda: _tell(_change_listeners, change, actor))


def hours_changed(worker_id: int, days: Iterable[date], what: str, *, actor) -> None:
    """Heures d'une intervention ajoutées, corrigées ou retirées par le bureau ; ``days`` : le
    jour, ou l'ancien puis le nouveau. « Mes heures » s'ouvre où elles sont maintenant."""
    days = list(days)
    dates = " et ".join(f"du {day:%d.%m.%Y}" for day in sorted(days))
    text = f"Heures {dates} {WORDS[what]} par le bureau"
    _changed(HoursChange(worker_id, days[-1], text), actor)


def overtime_changed(entry, *, removed: bool, actor) -> None:
    """Heures supplémentaires notées ou retirées par le bureau pour une personne suivie."""
    done = "retirées" if removed else "notées"
    text = f"Heures supplémentaires du {entry.day:%d.%m.%Y} {done} par le bureau"
    _changed(HoursChange(entry.worker_id, entry.day, text), actor)


def week_reopened(worker_id: int, monday: date, *, actor) -> None:
    """Semaine rouverte par la Direction : ses heures peuvent de nouveau changer."""
    text = f"{week_label(monday)} rouverte par la Direction"
    _changed(HoursChange(worker_id, monday, text), actor)
