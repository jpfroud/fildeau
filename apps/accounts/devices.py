"""Appareils des notifications d'un compte (lot L6, D-541, TM-111).

Un téléphone perdu dont on ferme les sessions ne doit plus rien afficher : le type et le numéro
d'une urgence s'écrivent sur son écran verrouillé. Cette app ne connaît pas les notifications
(frontière accounts ← … ← notifications, tests/test_boundaries.py) : elles inscrivent au
démarrage la fonction qui retire les appareils d'un compte.

``forget`` se fait dans la transaction du geste : les sessions fermées et les appareils retirés
s'enregistrent ensemble. Rien n'est au journal pour les appareils : le geste y est déjà.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

Remover = Callable[..., int]

_removers: list[Remover] = []


def register(remover: Remover) -> Remover:
    """Appelée au démarrage par l'app des notifications (une seule fois par fonction)."""
    if remover not in _removers:
        _removers.append(remover)
    return remover


def forget(account) -> int:
    """Retire tous les appareils de ce compte ; combien l'ont été."""
    return sum(remover(account) for remover in _removers)


@contextmanager
def use(*removers: Remover) -> Iterator[None]:
    """Remplace les fonctions inscrites le temps d'un essai."""
    before = list(_removers)
    _removers[:] = removers
    try:
        yield
    finally:
        _removers[:] = before


# Qui reçoit les alertes (constat P50-2) : l'app des notifications inscrit la lecture des comptes
# qui ont au moins un appareil ; « Employés » et la fiche d'un employé la lisent sans connaître
# les notifications. Vide sans inscription.
Reader = Callable[..., set]

_readers: list[Reader] = []


def register_reader(reader: Reader) -> Reader:
    """Appelée au démarrage par l'app des notifications (une seule fois par fonction)."""
    if reader not in _readers:
        _readers.append(reader)
    return reader


def with_alerts(people) -> set[int]:
    """Comptes de ``people`` dont un appareil reçoit les alertes ; une lecture par app inscrite."""
    found: set[int] = set()
    for reader in _readers:
        found |= reader(people)
    return found
