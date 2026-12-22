"""En-têtes de sécurité (FR-015) et adresse d'origine derrière Caddy."""

import pytest
from django.http import HttpResponse
from django.test import Client, RequestFactory

from apps.core.http import client_ip, client_network
from apps.core.middleware import (
    CONTENT_SECURITY_POLICY,
    SecurityHeadersMiddleware,
    content_security_policy,
)

pytestmark = pytest.mark.django_db

# Contrat de non-régression du lot F12 (revue R8, D10) : politique de contenu et permissions de
# toute page autre que la carte, octet pour octet ; la géolocalisation du navigateur reste refusée.
LITERAL_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)
LITERAL_PERMISSIONS = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


def test_signed_in_pages_are_never_stored(technicien, login_client):
    client = login_client(technicien)
    assert client.get("/")["Cache-Control"] == "no-store"
    assert client.get("/comptes/")["Cache-Control"] == "no-store"  # page « Accès refusé »


def test_login_page_is_never_stored():
    assert "no-store" in Client().get("/connexion/")["Cache-Control"]


def test_a_view_keeps_its_own_cache_policy():
    own = HttpResponse()
    own["Cache-Control"] = "private, max-age=86400"
    response = SecurityHeadersMiddleware(lambda request: own)(RequestFactory().get("/"))
    assert response["Cache-Control"] == "private, max-age=86400"


@pytest.mark.parametrize(
    ("forwarded", "expected"),
    [
        ("203.0.113.10", "203.0.113.10"),
        ("2001:db8:1:2:3:4:5:6", "2001:db8:1:2::"),
        ("2001:db8:1:2::ff", "2001:db8:1:2::"),
        ("::ffff:203.0.113.10", "203.0.113.10"),
        ("pas-une-adresse", "172.18.0.2"),
    ],
)
def test_client_network_counts_an_ipv6_block_as_one_origin(forwarded, expected):
    request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR=forwarded, REMOTE_ADDR="172.18.0.2")
    assert client_network(request) == expected


def test_client_network_without_any_address_is_empty():
    request = RequestFactory().get("/")
    request.META.pop("REMOTE_ADDR", None)
    assert client_network(request) == ""


def test_security_headers_on_https_pages():
    response = Client().get("/connexion/", HTTP_X_FORWARDED_PROTO="https")
    assert response["Strict-Transport-Security"] == "max-age=31536000"
    assert response["Content-Security-Policy"] == CONTENT_SECURITY_POLICY
    assert response["X-Frame-Options"] == "DENY"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Referrer-Policy"] == "same-origin"
    assert response["Cross-Origin-Opener-Policy"] == "same-origin"
    assert "camera=()" in response["Permissions-Policy"]


def test_the_policy_of_other_pages_is_unchanged_byte_for_byte(technicien, bureau, login_client):
    assert CONTENT_SECURITY_POLICY == LITERAL_POLICY
    for response in (
        Client().get("/connexion/"),
        login_client(technicien).get("/"),
        login_client(bureau).get("/planning/mois/"),
    ):
        assert response["Content-Security-Policy"] == LITERAL_POLICY
        assert response["Permissions-Policy"] == LITERAL_PERMISSIONS


def test_form_targets_widen_form_action_only():
    """Lot F13, revue RV1 : seule la page de départ de l'autorisation bexio élargit
    `form-action`, et rien d'autre ; sans argument, la politique reste celle de toujours."""
    assert content_security_policy() == LITERAL_POLICY
    assert content_security_policy(form_targets=()) == LITERAL_POLICY
    widened = content_security_policy(form_targets=("https://auth.example.com",))
    assert widened == LITERAL_POLICY.replace(
        "form-action 'self'", "form-action 'self' https://auth.example.com"
    )


def test_csp_forbids_inline_scripts_and_framing():
    assert "script-src 'self'" in CONTENT_SECURITY_POLICY
    assert "'unsafe-inline'" not in CONTENT_SECURITY_POLICY
    assert "frame-ancestors 'none'" in CONTENT_SECURITY_POLICY


def test_login_page_has_no_inline_script():
    content = Client().get("/connexion/").content.decode()
    assert "<script" not in content
    assert "style=" not in content


def test_session_and_csrf_cookies_are_protected():
    client = Client()
    response = client.get("/connexion/")
    csrf = response.cookies["csrftoken"]
    assert csrf["secure"]
    assert csrf["samesite"] == "Lax"


@pytest.mark.parametrize(
    ("forwarded", "remote", "expected"),
    [
        ("198.51.100.7, 203.0.113.10", "172.18.0.2", "203.0.113.10"),
        ("203.0.113.10", "172.18.0.2", "203.0.113.10"),
        ("2001:db8::1", "172.18.0.2", "2001:db8::1"),
        ("pas-une-adresse", "172.18.0.2", "172.18.0.2"),
        ("", "172.18.0.2", "172.18.0.2"),
    ],
)
def test_client_ip_uses_the_value_set_by_caddy(forwarded, remote, expected):
    request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR=forwarded, REMOTE_ADDR=remote)
    assert client_ip(request) == expected
