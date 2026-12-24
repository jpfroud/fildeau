"""Heures comptées, vues du planning (lot F6, spec 015, D-265, D-266, research.md R1).

Le planning ne connaît pas l'app des heures (frontière interventions ← timesheets,
tests/test_boundaries.py) : elle inscrit au démarrage un fournisseur qui rend quatre services.

- ``check_open(worker_ids, days)`` : appelée par chaque écriture d'heures, dans sa transaction.
  Elle verrouille les comptes concernés, puis refuse (``ValidationError``) un jour d'une
  semaine validée (D-266).
- ``changed(worker_id, days, what)`` : le bureau vient d'ajouter, de corriger ou de retirer des
  heures de cette personne (``corrections``) ; elle est prévenue après l'enregistrement (D-543).
- ``noted(worker_ids, day)`` : parmi elles, celles qui ont des heures supplémentaires notées ce
  jour-là (constat T2c-1).
- ``home(user, now)`` : le compteur « Heures du jour » de l'accueil du téléphone et l'adresse
  de « Mes heures ». Aucun gabarit du planning ne nomme une route des heures.

Sans fournisseur inscrit, un fournisseur vide : rien n'est verrouillé, et le compteur montre
les minutes saisies du jour, sans lien, comme avant le lot F6 (tests de 002, F4 et F5).
"""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime

from django.utils import timezone

from .models import TimeEntry, duration_label

ZERO = "0 h"

# Ce que le bureau a fait des heures d'une personne (``changed``).
ADDED, CORRECTED, REMOVED = "added", "corrected", "removed"


@dataclass(frozen=True)
class HomeHours:
    """Mini-tuile « Heures du jour » : « 2 h 30 », et l'adresse de « Mes heures » (vide : pas
    de lien)."""

    label: str
    url: str = ""


def entered_minutes(worker, day: date) -> int:
    """Minutes saisies par cet intervenant ce jour-là, toutes interventions confondues."""
    entries = TimeEntry.objects.filter(worker=worker, day=day, removed_at__isnull=True)
    return sum(entry.minutes for entry in entries)


def hours_label(minutes: int) -> str:
    """« 2 h 30 », ou « 0 h » sans minute."""
    return duration_label(minutes) if minutes else ZERO


class EmptyProvider:
    """Sans app des heures : aucune semaine verrouillée, les minutes saisies du jour."""

    def check_open(self, worker_ids: Iterable[int], days: Iterable[date], *, actor=None) -> None:
        return None

    def changed(self, worker_id: int, days: Iterable[date], what: str, *, actor) -> None:
        return None

    def noted(self, worker_ids: Iterable[int], day: date) -> set[int]:
        return set()

    def home(self, user, now: datetime) -> HomeHours:
        return HomeHours(hours_label(entered_minutes(user, timezone.localdate(now))))


EMPTY = EmptyProvider()
_providers: list = []


def register(found) -> object:
    """Appelée au démarrage par l'app des heures (un seul fournisseur)."""
    if found not in _providers:
        _providers[:] = [found]
    return found


def provider():
    """Le fournisseur inscrit, sinon le fournisseur vide."""
    return _providers[0] if _providers else EMPTY


def check_open(worker_ids: Iterable[int], days: Iterable[date], *, actor=None) -> None:
    """Refuse une écriture d'heures de ces personnes ces jours-là si une de leurs semaines est
    validée ; à appeler dans la transaction de l'écriture, avant d'écrire. ``actor`` : qui
    écrit (le message dit alors comment demander une correction de ses propres heures)."""
    provider().check_open(sorted(set(worker_ids)), sorted(set(days)), actor=actor)


def changed(worker_id: int, days: Iterable[date], what: str, *, actor) -> None:
    """Le bureau vient de changer des heures de cette personne ; à appeler dans la transaction de
    l'écriture. ``days`` : le jour concerné, ou l'ancien puis le nouveau (heures déplacées)."""
    provider().changed(worker_id, list(dict.fromkeys(days)), what, actor=actor)


def noted(worker_ids: Iterable[int], day: date) -> set[int]:
    return provider().noted(worker_ids, day)


def home(user, now: datetime) -> HomeHours:
    return provider().home(user, now)


@contextmanager
def use(found=None) -> Iterator[None]:
    """Remplace le fournisseur le temps d'un bloc ; sans argument, aucun (tests de 002)."""
    saved = list(_providers)
    _providers[:] = [found] if found is not None else []
    try:
        yield
    finally:
        _providers[:] = saved
