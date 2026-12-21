"""Aides des essais de bexio : connexion reliée par le faux bexio, sans réseau."""

from django.utils import timezone

from apps.bexio import connection as bexio_connection
from apps.bexio.models import Connection

REDIRECT = "https://fildeau.example.com/reglages/bexio/retour/"


def connect(fake, actor):
    """La Direction relie le compte bexio fictif (page d'autorisation simulée)."""
    verifier, challenge = bexio_connection.pkce_pair()
    code = fake.authorize(
        {
            "response_type": "code",
            "code_challenge_method": "S256",
            "code_challenge": challenge,
            "redirect_uri": REDIRECT,
            "client_id": "identifiant-factice",
        }
    )
    return bexio_connection.connect(actor, code=code, verifier=verifier, redirect_uri=REDIRECT)


def expire(connection):
    Connection.objects.filter(pk=connection.pk).update(access_expires_at=timezone.now())
    return Connection.objects.get(pk=connection.pk)
