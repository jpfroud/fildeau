"""Aide aux tests de concurrence : attendre qu'une connexion attende un verrou PostgreSQL."""

import time

import pytest
from django.db import connection


def wait_until_a_connection_waits_for_a_lock(deadline: float = 10.0) -> None:
    """Attente active bornée (pas de pause fixe) : une autre connexion attend un verrou."""
    end = time.monotonic() + deadline
    with connection.cursor() as cursor:
        while time.monotonic() < end:
            cursor.execute(
                "SELECT count(*) FROM pg_stat_activity"
                " WHERE wait_event_type = 'Lock' AND datname = current_database()"
            )
            if cursor.fetchone()[0]:
                return
    pytest.fail("La seconde opération n'attend pas le verrou.")
