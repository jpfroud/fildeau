"""Purge des tables techniques (data-model.md « Tables techniques »)."""

from datetime import timedelta

import pytest
from axes.models import AccessAttempt
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.db import connection
from django.utils import timezone

from apps.core.audit import record
from apps.core.fingerprint import table_counts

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
