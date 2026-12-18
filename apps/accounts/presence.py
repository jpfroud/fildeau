"""Absences du jour, pour la pastille de la page « Employés » (D-141).

Les comptes ne connaissent pas le planning (frontière accounts ← interventions) : l'app qui
gère les absences enregistre au démarrage une fonction qui rend, pour un jour, le motif de
l'absence en vigueur de chaque compte absent. Sans elle, personne n'est absent.
"""

from collections.abc import Callable
from datetime import date

Reader = Callable[[date], dict[int, str]]

_readers: list[Reader] = []


def register(reader: Reader) -> Reader:
    """Appelée au démarrage par l'app qui gère les absences (une seule fois par fonction)."""
    if reader not in _readers:
        _readers.append(reader)
    return reader


def away(day: date) -> dict[int, str]:
    """Motif de l'absence du jour (« conge », « formation », « autre »), par compte."""
    found: dict[int, str] = {}
    for reader in _readers:
        found.update(reader(day))
    return found
