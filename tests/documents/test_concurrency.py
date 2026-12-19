"""Gestes simultanés sur un document (lot F8 ; contracts/routes.md `documents:remove`, T033).

En vraies transactions : la ligne est verrouillée ; deux retraits en même temps, un seul passe
et un seul passe au journal ; une modification qui attend un retrait le trouve retiré.
"""

import pytest

from apps.core.models import AuditEntry
from apps.documents import services
from apps.documents.models import Document
from tests import factories
from tests.locks import race

pytestmark = pytest.mark.django_db(transaction=True)


def test_two_simultaneous_removals_pass_once(bureau, direction):
    document = factories.document(bureau)
    outcomes = race(
        lambda: services.remove(document, actor=bureau).pk,
        lambda: services.remove(document, actor=direction).pk,
    )
    assert outcomes == {"first": document.pk, "second": [services.ALREADY_REMOVED]}
    assert AuditEntry.objects.filter(action="document.remove").count() == 1
    assert Document.objects.get(pk=document.pk).removed_by == bureau


def test_a_change_waiting_for_a_removal_finds_it_removed(bureau):
    document = factories.document(bureau, label="Avant")
    outcomes = race(
        lambda: services.remove(document, actor=bureau).pk,
        lambda: services.update(document, actor=bureau, target=None, label="Après").pk,
    )
    assert outcomes["second"] == [services.ALREADY_REMOVED]
    document.refresh_from_db()
    assert (document.label, document.is_removed) == ("Avant", True)
    assert not AuditEntry.objects.filter(action="document.update").exists()
