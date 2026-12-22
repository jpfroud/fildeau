"""Aide aux essais d'un envoi refusé sans être lu (D-550)."""

from django.test import Client

from tests.conftest import LOGIN_URL


class Unread:
    """Envoi qu'aucune lecture ne doit toucher."""

    def read(self, *args):
        raise AssertionError("L'envoi a été lu.")

    readline = read


def browser() -> Client:
    """Navigateur sans compte qui a déjà ouvert la page de connexion : le jeton de ses formulaires
    est contrôlé, ce qui lirait l'envoi s'il arrivait jusque-là."""
    client = Client(enforce_csrf_checks=True)
    client.get(LOGIN_URL)
    return client


def send_unread(client, path, *, length=5_000_000, headers=None):
    return client.generic(
        "POST",
        path,
        content_type="application/x-www-form-urlencoded",
        headers=headers or {},
        **{"wsgi.input": Unread(), "CONTENT_LENGTH": str(length)},
    )
