"""Calcul des mots de passe, un à la fois par processus (D-880, TM-165).

Un calcul d'Argon2 demande beaucoup de mémoire : c'est ce qui protège les mots de passe, et ses
réglages restent ceux de Django. Les calculs d'un même processus passent donc l'un après l'autre ;
les autres pages continuent. Au-delà de ``MAX_WAIT_SECONDS``, la demande est refusée par une page
qui dit de réessayer (``middleware.BusyMiddleware``), sans compter un essai faux.

``encode`` et ``verify`` sont les deux seuls calculs de Django ; aucun n'appelle l'autre.
"""

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from django.contrib.auth.hashers import Argon2PasswordHasher

MAX_WAIT_SECONDS = 10
_slot = threading.BoundedSemaphore(1)


class TooBusyError(Exception):
    """Trop de mots de passe à vérifier en même temps : rien n'a été examiné."""


@contextmanager
def _turn() -> Iterator[None]:
    if not _slot.acquire(timeout=MAX_WAIT_SECONDS):
        raise TooBusyError
    try:
        yield
    finally:
        _slot.release()


class OneAtATimeArgon2PasswordHasher(Argon2PasswordHasher):
    """Argon2 de Django, mêmes réglages et même écriture : les mots de passe déjà enregistrés
    restent valables, et une version précédente lit les nouveaux."""

    def encode(self, password, salt):
        with _turn():
            return super().encode(password, salt)

    def verify(self, password, encoded):
        with _turn():
            return super().verify(password, encoded)
