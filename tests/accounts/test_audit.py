"""Journal de sécurité (FR-010, revue D7) et journal non modifiable."""

import pytest
from django.test import Client

from apps.core.audit import record
from apps.core.models import AuditEntry
from tests.conftest import PASSWORD, post_login

pytestmark = pytest.mark.django_db


def _all_text() -> str:
    return " ".join(
        f"{e.action} {e.object_type} {e.object_id} {e.field} {e.old_value} {e.new_value}"
        for e in AuditEntry.objects.all()
    )


def test_login_and_logout_are_logged(technicien):
    client = Client()
    post_login(client, "technicien.test", PASSWORD)
    client.post("/deconnexion/")
    login = AuditEntry.objects.get(action="auth.login")
    logout = AuditEntry.objects.get(action="auth.logout")
    assert login.actor == technicien
    assert logout.actor == technicien
    assert PASSWORD not in _all_text()


def test_failure_on_a_known_account_references_the_account(technicien):
    post_login(Client(), "technicien.test", "mauvais-essai")
    entry = AuditEntry.objects.get(action="auth.login_failed")
    assert entry.actor is None
    assert entry.object_id == str(technicien.pk)
    assert "mauvais-essai" not in _all_text()


def test_failure_on_an_unknown_account_does_not_keep_the_typed_text():
    typed = "Mon-Mot-De-Passe-Tape-Ici"
    post_login(Client(), typed, "peu-importe")
    entry = AuditEntry.objects.get(action="auth.login_failed")
    assert entry.object_id == ""
    assert entry.new_value == "compte inconnu"
    assert typed.lower() not in _all_text().lower()


def test_lockout_is_logged(technicien):
    client = Client()
    for _ in range(5):
        post_login(client, "technicien.test", "mauvais")
    entry = AuditEntry.objects.get(action="auth.lockout")
    assert entry.object_id == str(technicien.pk)


def test_entries_cannot_be_modified_or_deleted(technicien):
    entry = record("test.action", actor=technicien, object_type="account", object_id=1)
    entry.action = "autre"
    with pytest.raises(ValueError, match="jamais modifiée"):
        entry.save()
    with pytest.raises(ValueError, match="jamais supprimée"):
        entry.delete()
    assert AuditEntry.objects.get(pk=entry.pk).action == "test.action"


def test_anonymous_actor_is_stored_as_system():
    from django.contrib.auth.models import AnonymousUser

    entry = record("test.action", actor=AnonymousUser(), object_id=None, new_value=None)
    assert entry.actor is None
    assert (entry.object_id, entry.new_value) == ("", "")
    assert str(entry).endswith("test.action")
