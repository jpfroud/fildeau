"""Limites de connexion par compte et par adresse ; cookie d'appareil (T111, revue M1).

Seuils réduits pour garder les tests rapides ; les valeurs réelles sont vérifiées à part.
Adresses tirées des plages réservées à la documentation (RFC 5737, RFC 3849).
"""

import re
from datetime import timedelta

import pytest
from axes.models import AccessAttempt
from django.contrib.auth.backends import ModelBackend
from django.core import signing
from django.test import Client, RequestFactory
from django.utils import timezone

from apps.accounts import limits
from apps.core.models import AuditEntry
from config import settings as project_settings
from tests.conftest import ORIGIN, PASSWORD, post_login

pytestmark = pytest.mark.django_db

ACCOUNT_LIMIT = 3
ADDRESS_LIMIT = 4
WRONG = "mauvais-mot-de-passe"


@pytest.fixture(autouse=True)
def _small_limits(settings):
    settings.LOGIN_FAILURES_PER_ACCOUNT = ACCOUNT_LIMIT
    settings.LOGIN_FAILURES_PER_ADDRESS = ADDRESS_LIMIT


def _fail(username, origin=ORIGIN):
    return post_login(Client(), username, WRONG, origin=origin)


def _spread_attack(username, count=ACCOUNT_LIMIT):
    """Échecs sur un compte, chacun depuis une adresse différente (sous la limite d'axes)."""
    for number in range(count):
        _fail(username, origin=f"203.0.113.{20 + number}")


def _known_device(username):
    """Navigateur où le compte s'est connecté puis déconnecté : il garde le cookie d'appareil."""
    device = Client()
    assert post_login(device, username, PASSWORD, origin="192.0.2.10").status_code == 302
    assert device.post("/deconnexion/").status_code == 302
    return device


def _refused(response):
    content = response.content.decode()
    return (
        response.status_code == 429
        and "15\u00a0minutes" in content
        and "où vous vous êtes déjà connecté" in content
    )


def test_real_thresholds_are_higher_than_the_account_and_address_pair():
    assert project_settings.AXES_FAILURE_LIMIT == 5
    assert project_settings.LOGIN_FAILURES_PER_ACCOUNT == 10
    assert project_settings.LOGIN_FAILURES_PER_ADDRESS == 30
    device_age = project_settings.LOGIN_DEVICE_AGE
    assert device_age == timedelta(days=90)
    backends = project_settings.AUTHENTICATION_BACKENDS
    assert backends.index("apps.accounts.limits.LoginLimitsBackend") == 1
    assert backends[-1] == "django.contrib.auth.backends.ModelBackend"


def test_attack_spread_over_many_addresses_slows_the_account_down(technicien):
    _spread_attack("technicien.test")
    client = Client()
    response = post_login(client, "technicien.test", PASSWORD, origin="203.0.113.99")
    assert _refused(response)
    assert client.get("/").status_code == 302


def test_attack_does_not_lock_the_owner_out_of_a_known_device(technicien):
    device = _known_device("technicien.test")
    _spread_attack("technicien.test", count=ACCOUNT_LIMIT + 2)
    response = post_login(device, "technicien.test", PASSWORD, origin="198.51.100.50")
    assert response.status_code == 302
    assert device.get("/").status_code == 200


def test_many_accounts_tried_from_one_address_slow_that_address_down(technicien):
    for number in range(ADDRESS_LIMIT):
        _fail(f"inconnu.{number}")
    assert _refused(post_login(Client(), "technicien.test", PASSWORD))
    elsewhere = post_login(Client(), "technicien.test", PASSWORD, origin="198.51.100.60")
    assert elsewhere.status_code == 302


def test_known_device_behind_a_slowed_down_address_still_logs_in(technicien):
    device = _known_device("technicien.test")
    for number in range(ADDRESS_LIMIT + 2):
        _fail(f"inconnu.{number}")
    assert post_login(device, "technicien.test", PASSWORD).status_code == 302


def test_refused_attempt_never_checks_the_password(technicien, monkeypatch):
    _spread_attack("technicien.test")
    checked = []

    def spy(self, request, username=None, password=None, **kwargs):
        checked.append(username)

    monkeypatch.setattr(ModelBackend, "authenticate", spy)
    assert _refused(post_login(Client(), "technicien.test", PASSWORD, origin="203.0.113.99"))
    assert checked == []


ALERT = re.compile(r'<div class="errors" role="alert">.*?</div>', re.S)


def _alert(response) -> str:
    """Sans l'heure de la fin, qui change d'une minute à l'autre ; à heure figée, la page entière
    est comparée dans ``test_lockout.py``."""
    match = ALERT.search(response.content.decode())
    return re.sub(r"\d\d:\d\d", "", match.group(0)) if match else ""


def test_unknown_and_existing_accounts_are_slowed_down_alike(technicien):
    _spread_attack("technicien.test")
    _spread_attack("personne.inconnue")
    existing = post_login(Client(), "technicien.test", WRONG, origin="203.0.113.99")
    unknown = post_login(Client(), "personne.inconnue", WRONG, origin="203.0.113.99")
    assert _refused(existing)
    assert _refused(unknown)
    assert _alert(existing) == _alert(unknown) != ""


def test_below_the_limits_the_usual_message_stays(technicien):
    _spread_attack("technicien.test", count=ACCOUNT_LIMIT - 1)
    response = post_login(Client(), "technicien.test", WRONG, origin="203.0.113.99")
    assert response.status_code == 200
    assert "Identifiant ou mot de passe incorrect." in response.content.decode()


def test_refusals_are_written_to_the_security_log(technicien):
    _spread_attack("technicien.test")
    post_login(Client(), "technicien.test", PASSWORD, origin="203.0.113.99")
    entry = AuditEntry.objects.filter(action="auth.lockout").get()
    assert entry.object_id == str(technicien.pk)
    assert PASSWORD not in f"{entry.old_value}{entry.new_value}"


def test_slow_down_ends_after_15_minutes(technicien):
    _spread_attack("technicien.test")
    AccessAttempt.objects.update(attempt_time=timezone.now() - timedelta(minutes=16))
    response = post_login(Client(), "technicien.test", PASSWORD, origin="203.0.113.99")
    assert response.status_code == 302


def test_device_cookie_is_signed_and_sent_to_the_login_page_only(technicien):
    client = Client()
    post_login(client, "technicien.test", PASSWORD)
    cookie = client.cookies[limits.DEVICE_COOKIE]
    assert cookie["path"] == "/connexion/"
    assert cookie["httponly"]
    assert cookie["secure"]
    assert cookie["samesite"] == "Lax"
    assert int(cookie["max-age"]) == 90 * 24 * 60 * 60
    assert "technicien" not in cookie.value
    assert PASSWORD not in cookie.value


def test_tampered_device_cookie_is_ignored(technicien):
    device = _known_device("technicien.test")
    value = device.cookies[limits.DEVICE_COOKIE].value
    device.cookies[limits.DEVICE_COOKIE] = value[:-2] + ("AA" if value[-2:] != "AA" else "BB")
    _spread_attack("technicien.test")
    assert _refused(post_login(device, "technicien.test", PASSWORD, origin="203.0.113.99"))


def test_device_cookie_of_another_account_does_not_help(technicien, bureau):
    device = _known_device("bureau.test")
    _spread_attack("technicien.test")
    assert _refused(post_login(device, "technicien.test", PASSWORD, origin="203.0.113.99"))


def test_closing_the_sessions_also_ends_the_device_trust(technicien):
    device = _known_device("technicien.test")
    technicien.sessions_revoked_at = timezone.now()
    technicien.save(update_fields=["sessions_revoked_at"])
    _spread_attack("technicien.test")
    assert _refused(post_login(device, "technicien.test", PASSWORD, origin="203.0.113.99"))


def test_device_trust_expires(technicien, settings):
    device = _known_device("technicien.test")
    settings.LOGIN_DEVICE_AGE = timedelta(0)
    _spread_attack("technicien.test")
    assert _refused(post_login(device, "technicien.test", PASSWORD, origin="203.0.113.99"))


def _request_with_device(payload):
    request = RequestFactory().get("/connexion/")
    request.COOKIES[limits.DEVICE_COOKIE] = signing.dumps(payload, salt=limits.DEVICE_SALT)
    return request


@pytest.mark.parametrize("payload", [{"compte": 1}, [[1]], [["1", 1.0]], [[1, "hier"]], "x"])
def test_unexpected_device_cookie_content_is_ignored(payload):
    assert limits.known_accounts(_request_with_device(payload)) == {}


def test_old_account_entry_in_a_recent_cookie_is_not_trusted(technicien):
    old = (timezone.now() - timedelta(days=91)).timestamp()
    assert not limits.is_known_device(_request_with_device([[technicien.pk, old]]), technicien)
    recent = timezone.now().timestamp()
    assert limits.is_known_device(_request_with_device([[technicien.pk, recent]]), technicien)


def test_backend_ignores_calls_without_request_or_identifier():
    backend = limits.LoginLimitsBackend()
    assert backend.authenticate(None, username="technicien.test", password=PASSWORD) is None
    assert backend.authenticate(RequestFactory().post("/connexion/"), username="") is None


def test_shared_computer_remembers_the_five_latest_accounts(make_user):
    users = [make_user(f"poste.{number}") for number in range(limits.MAX_ACCOUNTS_PER_DEVICE + 1)]
    device = Client()
    for user in users:
        assert post_login(device, user.username, PASSWORD).status_code == 302
        device.post("/deconnexion/")
    request = RequestFactory().get("/connexion/")
    request.COOKIES[limits.DEVICE_COOKIE] = device.cookies[limits.DEVICE_COOKIE].value
    assert set(limits.known_accounts(request)) == {user.pk for user in users[1:]}


def test_ipv6_addresses_of_one_block_share_the_account_limit_of_axes(technicien, settings):
    """Seuils réels : seul le blocage d'axes (5 échecs) joue ici."""
    settings.LOGIN_FAILURES_PER_ACCOUNT = project_settings.LOGIN_FAILURES_PER_ACCOUNT
    settings.LOGIN_FAILURES_PER_ADDRESS = project_settings.LOGIN_FAILURES_PER_ADDRESS
    for number in range(1, 6):
        _fail("technicien.test", origin=f"2001:db8:1:2::{number}")
    response = post_login(Client(), "technicien.test", PASSWORD, origin="2001:db8:1:2::ff")
    assert response.status_code == 429
    assert "Connexion bloquée" in response.content.decode()
    other_block = post_login(Client(), "technicien.test", PASSWORD, origin="2001:db8:1:3::1")
    assert other_block.status_code == 302
