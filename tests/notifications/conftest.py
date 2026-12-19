"""Fixtures des notifications et des urgences (spec 004). Comptes et données fictifs.

Sans clés des notifications web (réglages vides, comme en test), aucun envoi aux appareils ne
part : les tests de l'envoi posent leurs clés et un faux service (``push.use_transport``).
"""

from datetime import date, datetime, time

import pytest
from django.utils import timezone

from apps.interventions import closures
from apps.notifications import push, webpush
from tests import factories


@pytest.fixture(autouse=True)
def _no_company_calendar():
    """Sans calendrier de l'entreprise : aucun jour fermé (comme les tests du planning)."""
    with closures.use():
        yield


@pytest.fixture(autouse=True)
def _push_inline():
    """Les envois partent dans le fil du test, jamais dans un fil à part."""
    with push.inline():
        yield


@pytest.fixture
def request_for(bureau):
    """Une demande « À planifier » créée par le bureau, sans rendez-vous."""

    def make(**extra):
        return factories.intervention(bureau, **extra)

    return make


@pytest.fixture
def open_request(request_for):
    return request_for(subject="Fuite sous l'évier")


@pytest.fixture
def push_keys(settings):
    """Une paire de clés du serveur et l'adresse du site : les appareils peuvent recevoir."""
    public, private = webpush.new_pair()
    settings.FILDEAU_PUSH_PUBLIC_KEY = public
    settings.FILDEAU_PUSH_PRIVATE_KEY = private
    settings.CSRF_TRUSTED_ORIGINS = ["https://fildeau.example.test"]
    return public


class FakePushService:
    """Faux service de notification : garde chaque envoi et répond le code choisi."""

    def __init__(self, status=201):
        self.status = status
        self.calls = []

    def __call__(self, url, headers, body, timeout):
        self.calls.append({"url": url, "headers": headers, "body": body, "timeout": timeout})
        if isinstance(self.status, Exception):
            raise self.status
        return self.status


@pytest.fixture
def push_service(push_keys):
    service = FakePushService()
    with push.use_transport(service):
        yield service


def at(hour: int, minute: int = 0, day: date | None = None) -> datetime:
    """Un moment du jour (heure de Zurich), aujourd'hui par défaut."""
    day = day or timezone.localdate()
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))
