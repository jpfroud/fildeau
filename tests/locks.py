"""Aide aux tests de concurrence : attendre qu'une connexion attende un verrou PostgreSQL."""

import threading
import time

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction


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


def race(first, second) -> dict:
    """Deux opérations en même temps : ``first`` garde sa transaction ouverte jusqu'à ce que
    ``second`` attende son verrou. Rend le résultat de chacune, ou ses messages d'erreur."""
    inside, release = threading.Event(), threading.Event()
    outcomes, errors = {}, []

    def run(name, action, hold):
        try:
            with transaction.atomic():
                outcomes[name] = action()
                if hold:
                    inside.set()
                    release.wait(timeout=10)
        except ValidationError as error:
            outcomes[name] = error.messages
        except Exception as error:  # remonté par l'assertion ci-dessous
            errors.append(error)
        finally:
            connection.close()

    holder = threading.Thread(target=run, args=("first", first, True))
    holder.start()
    assert inside.wait(timeout=10)
    latecomer = threading.Thread(target=run, args=("second", second, False))
    latecomer.start()
    wait_until_a_connection_waits_for_a_lock()
    release.set()
    for thread in (holder, latecomer):
        thread.join(timeout=30)
    assert errors == []
    return outcomes
