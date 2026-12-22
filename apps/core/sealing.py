"""Scellement des secrets gardés en base (D-161, revue RV6 du lot F13).

Un secret est chiffré (Fernet) avec une clé dérivée (HKDF-SHA256) de `SECRET_KEY` et d'une
étiquette propre à son usage : deux étiquettes ne se lisent jamais l'une l'autre. Les clés de
`SECRET_KEY_FALLBACKS` lisent encore ce qui a été scellé avant un changement de clé ; le
résultat le dit, pour que l'appelant rescelle avec la clé du moment.
"""

import base64
import functools

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings
from django.views.decorators.debug import sensitive_variables


class Unreadable(Exception):
    """Aucune clé ne lit le secret (clé secrète changée sans garder l'ancienne)."""


@functools.lru_cache(maxsize=16)
@sensitive_variables()
def derive(secret_key: str, label: bytes) -> bytes:
    """Clé de 32 octets propre à une étiquette."""
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=label).derive(
        secret_key.encode()
    )


def secret_keys() -> list[str]:
    """La clé du moment d'abord, puis les anciennes encore admises."""
    return [settings.SECRET_KEY, *settings.SECRET_KEY_FALLBACKS]


def _fernets(label: bytes) -> list[Fernet]:
    return [Fernet(base64.urlsafe_b64encode(derive(key, label))) for key in secret_keys()]


@sensitive_variables()
def seal(label: bytes, text: str) -> str:
    """Le texte chiffré avec la clé du moment."""
    return _fernets(label)[0].encrypt(text.encode()).decode()


@sensitive_variables()
def unseal(label: bytes, token: str) -> tuple[str, bool]:
    """Le texte en clair, et vrai s'il a fallu une ancienne clé (à resceller)."""
    for index, fernet in enumerate(_fernets(label)):
        try:
            return fernet.decrypt(token.encode()).decode(), index > 0
        except InvalidToken:
            continue
    raise Unreadable
