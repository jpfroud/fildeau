"""Fixtures des bons reçus : dossier des fichiers à part, régie et bons fictifs."""

import itertools

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.intake import services
from apps.intake.models import Source
from tests import factories

from . import samples


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture(autouse=True)
def _own_street_numbers(monkeypatch):
    """Un immeuble fabriqué ne prend jamais l'adresse du bon d'essai (« Rue des Essais 12 »)."""
    monkeypatch.setattr(factories, "_street_numbers", itertools.count(100))


@pytest.fixture
def regie(db):
    return factories.requester(
        samples.REGIE, email=samples.REGIE_EMAIL, address=samples.REGIE_ADDRESS
    )


def upload(content: bytes, name: str = "bon.pdf", declared: str = "application/pdf"):
    return SimpleUploadedFile(name, content, content_type=declared)


@pytest.fixture
def deposit(bureau):
    """Dépôt d'un fichier par le bureau, par le service (comme la vue de dépôt)."""

    def make(content: bytes | None = None, name: str = "bon.pdf", declared="application/pdf"):
        prepared = services.prepare(upload(content or samples.bon_pdf(), name, declared))
        return services.store([prepared], source=Source.DEPOT, actor=bureau)[0]

    return make
