"""Fixtures des tests des sous-traitants (spec 018). Comptes, entreprises et données fictifs.

L'heure se fixe en heure de Genève (``Europe/Zurich``) : la fin d'accès se lit au jour de
Genève (D-303). Comme les tests des chantiers, ceux-ci tournent sans calendrier de l'entreprise
(aucun jour férié ni fermeture), avec les fichiers dans un dossier jetable et les envois aux
appareils dans le fil du test.
"""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pyotp
import pytest
from django.utils import timezone

from apps.accounts import two_factor
from apps.accounts.models import TwoFactor
from apps.interventions import closures
from apps.notifications import push
from tests import factories
from tests.conftest import PASSWORD

GENEVA = ZoneInfo("Europe/Zurich")


@pytest.fixture(autouse=True)
def _no_company_calendar():
    with closures.use():
        yield


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture(autouse=True)
def _push_inline():
    with push.inline():
        yield


class GenevaClock:
    """Heure de ``timezone.now`` fixée à un moment de Genève, changeable pendant le test."""

    def __init__(self, monkeypatch):
        self.value = timezone.now()
        monkeypatch.setattr(timezone, "now", lambda: self.value)

    def set(self, year, month, day, hour=12, minute=0, second=0) -> datetime:
        local = datetime(year, month, day, hour, minute, second, tzinfo=GENEVA)
        self.value = local.astimezone(UTC)
        return self.value


@pytest.fixture
def geneva(monkeypatch):
    return GenevaClock(monkeypatch)


def activate_two_factor(user) -> str:
    """Application de double authentification active (secret fictif), sans passer par les
    pages ; rend le secret, pour calculer des codes."""
    secret = pyotp.random_base32(32)
    TwoFactor.objects.update_or_create(
        user=user,
        defaults={
            "secret": two_factor._encrypt(secret),
            "confirmed_at": timezone.now() - timedelta(minutes=5),
            "pending_secret": "",
            "deadline": None,
            "last_step": 0,
            "failures": 0,
            "last_failure_at": None,
        },
    )
    return secret


@pytest.fixture
def firm(bureau):
    """Entreprise fictive, créée par le bureau."""
    return factories.company(bureau)


@pytest.fixture
def subcontractor(firm):
    """Sous-traitant prêt : mot de passe changé, application active, accès ouvert 90 jours."""
    user = factories.subcontractor(firm, password=PASSWORD, first_name="Sam", last_name="Exemple")
    activate_two_factor(user)
    return user


@pytest.fixture
def subcontractor_client(subcontractor, login_client):
    """Client connecté du sous-traitant prêt (double authentification réglée)."""
    return login_client(subcontractor)
