"""Aides des tests de la double authentification (lot T2) : comptes équipés, heure figée."""

import time
from dataclasses import dataclass
from datetime import timedelta

import pyotp
import pytest
from django.utils import timezone

from apps.accounts import two_factor
from apps.accounts.models import TwoFactor

CODE_URL = "/connexion/code/"
RECOVERY_URL = "/connexion/code-de-secours/"
TWO_FACTOR_URL = "/profil/double-authentification/"
REPLACE_URL = "/profil/double-authentification/changer/"
CODES_URL = "/profil/double-authentification/codes-de-secours/"


@dataclass
class Enrolled:
    """Compte équipé : secret de l'application (fictif) et codes de secours en clair."""

    secret: str
    codes: list[str]

    def code(self, steps: int = 0) -> str:
        """Code de l'application pour la période courante, ou ``steps`` périodes plus loin."""
        return pyotp.TOTP(self.secret).at(time.time() + steps * two_factor.INTERVAL)


@pytest.fixture
def enroll():
    """Active la double authentification d'un compte, sans passer par les pages."""

    def make(user, *, activated=None):
        secret = pyotp.random_base32(32)
        TwoFactor.objects.update_or_create(
            user=user,
            defaults={
                "secret": two_factor._encrypt(secret),
                "confirmed_at": activated or timezone.now() - timedelta(minutes=5),
                "pending_secret": "",
                "deadline": None,
                "last_step": 0,
                "failures": 0,
                "last_failure_at": None,
            },
        )
        return Enrolled(secret=secret, codes=two_factor._new_codes(user))

    return make


@pytest.fixture
def clock(monkeypatch):
    """Heure figée au milieu d'une période de 30 secondes : codes de l'application exacts.

    Seul ``time.time`` (pyotp, signatures) est figé ; ``timezone.now`` reste l'heure réelle,
    à quelques secondes près.
    """

    class Clock:
        value = float((int(time.time()) // two_factor.INTERVAL) * two_factor.INTERVAL + 15)

        def advance(self, seconds: float) -> None:
            self.value += seconds

    frozen = Clock()
    monkeypatch.setattr(time, "time", lambda: frozen.value)
    return frozen


def pending_secret(user) -> str:
    """Secret de l'application en attente (celui du code QR affiché)."""
    return two_factor._decrypt(TwoFactor.objects.get(user=user).pending_secret)[0]


def code_for(secret: str, steps: int = 0) -> str:
    return pyotp.TOTP(secret).at(time.time() + steps * two_factor.INTERVAL)
