"""Fixtures des tests des sous-traitants (spec 018). Comptes, entreprises et données fictifs.

L'heure se fixe en heure de Genève (``Europe/Zurich``) : la fin d'accès se lit au jour de
Genève (D-303). Comme les tests des chantiers, ceux-ci tournent sans calendrier de l'entreprise
(aucun jour férié ni fermeture), avec les fichiers dans un dossier jetable et les envois aux
appareils dans le fil du test.
"""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.interventions import closures
from apps.notifications import push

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
