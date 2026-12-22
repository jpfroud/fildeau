"""Réinitialisation par la Direction ou par la commande du serveur ; état dans les comptes (US6)."""

import re
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import RecoveryCode, TwoFactor
from apps.core.models import AuditEntry
from tests.conftest import PASSWORD, post_login

pytestmark = pytest.mark.django_db


def _url(account):
    return f"/comptes/{account.pk}/double-authentification/"


def test_direction_resets_another_account_after_confirming(login_client, direction, bureau, enroll):
    enroll(bureau)
    client = login_client(direction)
    confirm = client.get(_url(bureau))
    assert confirm.status_code == 200
    assert "Réinitialiser la double authentification" in confirm.content.decode()
    response = client.post(_url(bureau))
    assert response.status_code == 302 and response.url == f"/comptes/{bureau.pk}/"
    assert not TwoFactor.objects.filter(user=bureau).exists()
    assert not RecoveryCode.objects.filter(user=bureau).exists()
    bureau.refresh_from_db()
    assert bureau.sessions_revoked_at is not None
    entry = AuditEntry.objects.get(action="account.2fa_reset")
    assert entry.actor == direction and entry.object_id == str(bureau.pk)
    detail = client.get(f"/comptes/{bureau.pk}/").content.decode()
    assert "Dernière réinitialisation" in detail and "Dana Direction" in detail


def test_reset_closes_the_open_sessions_of_the_account(login_client, direction, bureau, enroll):
    enroll(bureau)
    victim = login_client(bureau)
    assert victim.get("/").status_code == 200
    login_client(direction).post(_url(bureau))
    response = victim.get("/")
    assert response.status_code == 302 and response.url.startswith("/connexion/")


def test_after_a_reset_the_next_login_starts_a_new_week(login_client, direction, bureau):
    TwoFactor.objects.create(user=bureau, deadline=timezone.now() - timedelta(days=2))
    assert post_login(Client(), "bureau.test", PASSWORD).status_code == 403
    login_client(direction).post(_url(bureau))
    assert post_login(Client(), "bureau.test", PASSWORD).status_code == 302
    assert TwoFactor.objects.get(user=bureau).deadline > timezone.now() + timedelta(days=6)


def test_direction_cannot_reset_its_own_two_factor(login_client, direction, enroll):
    enroll(direction)
    client = login_client(direction)
    response = client.post(_url(direction), follow=True)
    assert "Vous ne pouvez pas réinitialiser votre propre double authentification" in (
        response.content.decode()
    )
    assert TwoFactor.objects.filter(user=direction).exists()
    assert not AuditEntry.objects.filter(action="account.2fa_reset").exists()


@pytest.mark.parametrize("role", ["bureau", "technicien"])
def test_only_the_direction_can_reset(login_client, make_user, bureau, enroll, role):
    enroll(bureau)
    other = make_user(f"autre.{role}", role=role)
    for method in ("get", "post"):
        assert getattr(login_client(other), method)(_url(bureau)).status_code == 403
    assert TwoFactor.objects.filter(user=bureau).exists()


def test_unknown_account_is_not_found(login_client, direction):
    assert (
        login_client(direction).get("/comptes/999999/double-authentification/").status_code == 404
    )


def test_server_command_resets_and_journals_it(enroll, bureau, capsys):
    enroll(bureau)
    call_command("reset_two_factor", username="Bureau.Test")
    assert not TwoFactor.objects.filter(user=bureau).exists()
    entry = AuditEntry.objects.get(action="account.2fa_reset")
    assert entry.actor is None and entry.new_value == "commande du serveur"
    assert "réinitialisée ; sessions fermées" in capsys.readouterr().out
    with pytest.raises(CommandError, match="Aucun compte"):
        call_command("reset_two_factor", username="personne")


def test_account_detail_shows_the_state_and_the_reset_button_only_when_useful(
    login_client, direction, bureau, technicien, enroll
):
    client = login_client(direction)
    office = client.get(f"/comptes/{bureau.pk}/").content.decode()
    assert "Pas encore demandée" in office
    assert _url(bureau) not in office
    field = client.get(f"/comptes/{technicien.pk}/").content.decode()
    assert "Pas activée (facultative)" in field and _url(technicien) not in field
    enroll(bureau)
    active = client.get(f"/comptes/{bureau.pk}/").content.decode()
    assert "Activée" in active and _url(bureau) in active
    own = client.get(f"/comptes/{direction.pk}/").content.decode()
    assert _url(direction) not in own


def test_account_states_are_on_the_account_page_not_in_the_list(
    login_client, direction, make_user, enroll
):
    # La liste « Employés » suit la maquette s1-16 (D-201) : l'état de la double
    # authentification est dans « Compte et accès » ; la liste garde un nombre fixe de lectures.
    client = login_client(direction)
    client.get("/employes/")
    with CaptureQueriesContext(connection) as few:
        client.get("/employes/")
    users = []
    for index in range(4):
        user = make_user(f"bureau.{index}", role="bureau")
        if index % 2:
            enroll(user)
        else:
            TwoFactor.objects.create(user=user, deadline=timezone.now() + timedelta(days=2))
        users.append(user)
    with CaptureQueriesContext(connection) as many:
        content = client.get("/employes/").content.decode()
    assert len(many) == len(few)
    assert "double authentification" not in content
    assert "Activée" in client.get(f"/comptes/{users[1].pk}/").content.decode()
    # A-F11 (D-393) : la pastille dit la date, qui tient au téléphone ; la fiche, le moment
    # « 28.12.2026 à 23:15 », comme le rappel de la connexion.
    page = client.get(f"/comptes/{users[0].pk}/").content.decode()
    assert re.search(r">À activer avant le \d{2}\.\d{2}\.\d{4}</span>", page)
    assert re.search(r"Date limite : \d{2}\.\d{2}\.\d{4} à \d{2}:\d{2}\.", page)
