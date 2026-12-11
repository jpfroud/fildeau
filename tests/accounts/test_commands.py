"""Commande create_account : mot de passe saisi au terminal, jamais en argument."""

import io
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.core.models import AuditEntry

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
