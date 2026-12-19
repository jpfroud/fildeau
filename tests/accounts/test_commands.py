"""Commandes des comptes : create_account (mot de passe saisi au terminal, jamais en argument)
et seed_demo avec le second facteur des comptes fictifs du bureau (spec 013, T019)."""

import io
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client

from apps.accounts import two_factor
from apps.accounts.models import TwoFactor
from apps.core.models import AuditEntry
from tests.accounts.conftest import CODE_URL, code_for
from tests.conftest import post_login

pytestmark = pytest.mark.django_db

STRONG = "Premier-Compte-2026!"


def _create(answers, *args):
    with mock.patch("getpass.getpass", side_effect=answers):
        call_command(
            "create_account",
            "--username",
            "Dana.Direction",
            "--role",
            "direction",
            *args,
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )


def test_create_first_direction_account():
    _create([STRONG, STRONG], "--first-name", "Dana")
    user = get_user_model().objects.get(username="dana.direction")
    assert user.role == "direction"
    assert user.check_password(STRONG)
    assert user.must_change_password is False
    entry = AuditEntry.objects.get(action="account.create")
    assert entry.actor is None
    assert STRONG not in entry.new_value


def test_provisional_option_forces_a_change():
    _create([STRONG, STRONG], "--provisional")
    assert get_user_model().objects.get(username="dana.direction").must_change_password


def test_mismatch_then_weak_then_valid_password():
    _create(["Un-Essai-2026!", "Autre-Essai-2026!", "court", "court", STRONG, STRONG])
    assert get_user_model().objects.filter(username="dana.direction").exists()


def test_three_invalid_answers_abort():
    with pytest.raises(CommandError, match="3 essais"):
        _create(["court"] * 6)
    assert not get_user_model().objects.exists()


def test_existing_account_is_refused(make_user):
    make_user("dana.direction", role="direction")
    with pytest.raises(CommandError, match="existe déjà"):
        _create([STRONG, STRONG])


def test_empty_username_is_refused():
    with pytest.raises(CommandError, match="vide"):
        call_command("create_account", "--username", "  ", "--role", "bureau")


def test_invalid_username_is_refused_before_the_password():
    with mock.patch("getpass.getpass") as ask, pytest.raises(CommandError, match="non valide"):
        call_command("create_account", "--username", "jean pierre", "--role", "bureau")
    ask.assert_not_called()
    assert not get_user_model().objects.exists()


# --- seed_demo : second facteur des comptes fictifs du bureau (spec 013, T019) --------------

# Valeurs fictives en base 32, sans forme de vrai secret.
TOTP_DIRECTION = "DIRECTIONDEMO" + "A" * 19
TOTP_BUREAU = "BUREAUDEMO" + "B" * 22
DEMO = "Demo-Fictif-2026!"
OFFICE = (("direction.demo", TOTP_DIRECTION), ("bureau.demo", TOTP_BUREAU))


@pytest.fixture
def demo_env(monkeypatch):
    """Variables de la préproduction (config/demo.env), passées par leur nom à seed_demo."""
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    monkeypatch.setenv("FILDEAU_DEMO_PASSWORD", DEMO)
    monkeypatch.setenv("FILDEAU_DEMO_TOTP_DIRECTION", TOTP_DIRECTION)
    monkeypatch.setenv("FILDEAU_DEMO_TOTP_BUREAU", TOTP_BUREAU)


def _seed() -> str:
    out, err = io.StringIO(), io.StringIO()
    call_command("seed_demo", stdout=out, stderr=err)
    return out.getvalue() + err.getvalue()


def test_seed_demo_enrolls_the_office_accounts_with_the_given_secrets(demo_env, clock):
    output = _seed()
    for username, secret in OFFICE:
        client = Client()
        response = post_login(client, username, DEMO)
        assert response.status_code == 302
        assert response["Location"] == CODE_URL
        response = client.post(CODE_URL, {"code": code_for(secret)})
        assert response.status_code == 302
        assert response["Location"] == "/"
        assert client.get("/").status_code == 200
    # Le technicien n'a pas de second facteur : connexion directe, comme avant.
    response = post_login(Client(), "technicien.demo", DEMO)
    assert response.status_code == 302
    assert response["Location"] == "/"
    entries = AuditEntry.objects.filter(action="account.2fa_enabled")
    assert entries.count() == 2
    for value in (DEMO, TOTP_DIRECTION, TOTP_BUREAU):
        assert value not in output
        assert not any(value in entry.new_value for entry in entries)


def test_seed_demo_without_the_secrets_keeps_the_accounts_of_today(monkeypatch, clock):
    """Poste local et E2E : mot de passe seul, sans second facteur, comme avant le lot T4."""
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    monkeypatch.setenv("FILDEAU_DEMO_PASSWORD", DEMO)
    monkeypatch.delenv("FILDEAU_DEMO_TOTP_DIRECTION", raising=False)
    monkeypatch.delenv("FILDEAU_DEMO_TOTP_BUREAU", raising=False)
    _seed()
    assert not TwoFactor.objects.exclude(secret="").exists()
    for username, _secret in OFFICE:
        response = post_login(Client(), username, DEMO)
        assert response.status_code == 302
        assert response["Location"] == "/"


def test_seed_demo_again_keeps_a_used_code_refused(demo_env, clock):
    _seed()
    user = get_user_model().objects.get(username="direction.demo")
    code = code_for(TOTP_DIRECTION)
    assert two_factor.check_code(user, code, two_factor.TOTP).ok
    _seed()
    assert not two_factor.check_code(user, code, two_factor.TOTP).ok
    clock.advance(two_factor.INTERVAL)
    assert two_factor.check_code(user, code_for(TOTP_DIRECTION), two_factor.TOTP).ok


@pytest.mark.parametrize(
    "value",
    # Signes hors base 32 ; 16 caractères (10 octets) : trop court.
    ["pas-du-base-32!", "A" * 16],
)
def test_seed_demo_refuses_an_unusable_secret_before_any_change(demo_env, monkeypatch, value):
    monkeypatch.setenv("FILDEAU_DEMO_TOTP_BUREAU", value)
    with pytest.raises(CommandError, match="FILDEAU_DEMO_TOTP_BUREAU") as caught:
        _seed()
    assert value not in str(caught.value)
    assert not get_user_model().objects.exists()
