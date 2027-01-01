"""Purge des tables techniques (data-model.md « Tables techniques »)."""

import io
import logging
import uuid
from datetime import timedelta

import pytest
from axes.models import AccessAttempt
from django.apps import apps as django_apps
from django.contrib.sessions.models import Session
from django.core.management import CommandError, call_command
from django.db import connection
from django.utils import timezone

from apps.core.audit import record
from apps.core.fingerprint import table_counts
from apps.core.management.commands.purge_expired import HOOK_FAILED
from apps.core.models import FormSubmission
from apps.interventions.models import FieldSubmission
from tests import factories

pytestmark = pytest.mark.django_db


def _attempt(age: timedelta) -> AccessAttempt:
    attempt = AccessAttempt.objects.create(
        username="technicien.test",
        ip_address="203.0.113.10",
        user_agent=f"test-{age.days}",
        http_accept="text/html",
        path_info="/connexion/",
        failures_since_start=1,
    )
    AccessAttempt.objects.filter(pk=attempt.pk).update(attempt_time=timezone.now() - age)
    return attempt


def test_purge_removes_only_expired_technical_rows(technicien):
    record("test.action", actor=technicien)
    now = timezone.now()
    Session.objects.create(session_key="expiree", session_data="", expire_date=now - timedelta(1))
    Session.objects.create(session_key="valide", session_data="", expire_date=now + timedelta(1))
    old = _attempt(timedelta(days=91))
    recent = _attempt(timedelta(days=1))
    before = table_counts(connection)

    call_command("purge_expired", stdout=None)

    assert list(Session.objects.values_list("session_key", flat=True)) == ["valide"]
    assert not AccessAttempt.objects.filter(pk=old.pk).exists()
    assert AccessAttempt.objects.filter(pk=recent.pk).exists()
    assert table_counts(connection) == before


def test_a_failing_hook_does_not_stop_the_next_ones(monkeypatch, caplog):
    """Revue D9 du lot F12 : chaque crochet est isolé ; un échec est écrit au journal avec l'app et
    le type seulement, les crochets suivants tournent, et la commande finit en erreur."""
    ran = []

    def failing():
        ran.append("intake")
        raise RuntimeError("Rue Fictive 1, Camille Exemple")  # jamais recopié

    def following():
        ran.append("notifications")
        return "Notifications anciennes : 0 supprimée(s)."

    monkeypatch.setattr(django_apps.get_app_config("intake"), "purge_expired", failing)
    monkeypatch.setattr(django_apps.get_app_config("notifications"), "purge_expired", following)
    out = io.StringIO()
    with caplog.at_level(logging.ERROR), pytest.raises(CommandError) as raised:
        call_command("purge_expired", stdout=out)

    assert ran == ["intake", "notifications"]
    assert "Notifications anciennes : 0 supprimée(s)." in out.getvalue()
    assert raised.value.returncode == HOOK_FAILED
    errors = [record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR]
    assert errors == ["effacement de la nuit en échec pour intake (RuntimeError)"]
    assert "Fictive" not in caplog.text
    assert "Fictive" not in str(raised.value)


def test_without_failure_every_hook_reports_and_the_command_succeeds(monkeypatch):
    monkeypatch.setattr(
        django_apps.get_app_config("intake"), "purge_expired", lambda: "Bons : 0 supprimé(s)."
    )
    out = io.StringIO()
    call_command("purge_expired", stdout=out)
    assert "Bons : 0 supprimé(s)." in out.getvalue()


def test_send_tokens_are_forgotten_after_ninety_days(bureau):
    """Jetons d'envoi (D-908) : au-delà de 90 jours ils partent, les saisies restent."""
    job = factories.intervention(bureau)
    now = timezone.now()
    for model, extra in (
        (FormSubmission, {"path": "/essai/"}),
        (FieldSubmission, {"intervention": job}),
    ):
        for days in (91, 89):
            model.objects.create(
                token=uuid.uuid4(), actor=bureau, created_at=now - timedelta(days=days), **extra
            )
    out = io.StringIO()
    call_command("purge_expired", stdout=out)
    for model in (FormSubmission, FieldSubmission):
        (kept,) = model.objects.all()
        assert now - kept.created_at == timedelta(days=89)
    assert "Jetons d'envoi anciens effacés : 1." in out.getvalue()
    assert "Jetons d'envoi du terrain anciens effacés : 1." in out.getvalue()
    assert type(job).objects.filter(pk=job.pk).exists()
