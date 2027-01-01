"""Compte qui quitte le Bureau ou la Direction (lot L6, D-549 ; FR-031 des spec 004 et 012).

Chaque page contrôle le rôle du moment ; ce qu'un compte a déjà reçu, lui, reste : ses lignes de la
cloche. Cette app ne les connaît pas (accounts ← … ← notifications, tests/test_boundaries.py) :
l'app qui les garde inscrit au démarrage ce qu'elle fait quand un compte perd des droits. Ses
groupes de discussion ne se quittent pas d'eux-mêmes : la Direction les lit dans ``open_work``.

``changed`` se fait dans la transaction de l'enregistrement du rôle.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from .models import Role, User

# La Direction a aussi les droits du Bureau ; un technicien n'a ni les uns ni les autres.
RANKS = {Role.DIRECTION: 2, Role.BUREAU: 1}

Listener = Callable[[User], object]

_listeners: list[Listener] = []


def register(listener: Listener) -> Listener:
    """Appelée au démarrage par l'app qui garde quelque chose (une seule fois par fonction)."""
    if listener not in _listeners:
        _listeners.append(listener)
    return listener


# « Intervient sur le terrain » vient d'être coché (D-886) : chaque app inscrite fait sa part et
# rend ce qu'il faut dire à la Direction.
FieldListener = Callable[..., list[str]]

_field_listeners: list[FieldListener] = []


def register_field(listener: FieldListener) -> FieldListener:
    """Appelée au démarrage par l'app des employés (une seule fois par fonction)."""
    if listener not in _field_listeners:
        _field_listeners.append(listener)
    return listener


def joined_field(account: User, *, actor) -> list[str]:
    """Dans la transaction de l'enregistrement du compte."""
    return [text for listener in _field_listeners for text in listener(account, actor=actor)]


def loses_rights(before: str, after: str) -> bool:
    """De la Direction au Bureau, ou de l'un des deux au terrain."""
    return RANKS.get(after, 0) < RANKS.get(before, 0)


def changed(account: User, before: str) -> bool:
    """Le nouveau rôle de ce compte est enregistré : si des droits se perdent, chaque app inscrite
    fait sa part. Rend vrai dans ce cas."""
    if not loses_rights(before, account.role):
        return False
    for listener in list(_listeners):
        listener(account)
    return True


@contextmanager
def use(*listeners: Listener) -> Iterator[None]:
    """Remplace les fonctions inscrites le temps d'un essai."""
    before = list(_listeners)
    _listeners[:] = listeners
    try:
        yield
    finally:
        _listeners[:] = before
