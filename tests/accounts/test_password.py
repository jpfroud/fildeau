"""Mot de passe provisoire imposé et règles de mot de passe (FR-006, FR-008)."""

import re

import pytest
from django.conf import settings

from apps.core.models import AuditEntry
from tests.conftest import PASSWORD

pytestmark = pytest.mark.django_db

NEW_PASSWORD = "Nouveau-Siphon-2027!"


def _change(client, old, new1, new2=None):
    return client.post(
        "/mot-de-passe/",
        {"old_password": old, "new_password1": new1, "new_password2": new2 or new1},
    )


def test_passwords_are_hashed_with_argon2(technicien):
    assert technicien.password.startswith("argon2")
    assert PASSWORD not in technicien.password


def test_provisional_password_must_be_changed_first(make_user, login_client):
    user = make_user("nouveau.tech", role="technicien", must_change_password=True)
    client = login_client(user)
    response = client.get("/")
    assert response.status_code == 302
    assert response.url == "/mot-de-passe/"
    assert client.get("/comptes/").url == "/mot-de-passe/"
    page = client.get("/mot-de-passe/")
    assert page.status_code == 200
    assert "provisoire" in page.content.decode()

    response = _change(client, PASSWORD, NEW_PASSWORD)
    assert response.status_code == 302
    user.refresh_from_db()
    assert user.must_change_password is False
    assert user.check_password(NEW_PASSWORD)
    assert client.get("/").status_code == 200
    assert AuditEntry.objects.filter(action="account.password_change").exists()


def test_logout_stays_possible_with_a_provisional_password(make_user, login_client):
    user = make_user("nouveau.tech", role="technicien", must_change_password=True)
    response = login_client(user).post("/deconnexion/")
    assert response.status_code == 302
    assert response.url == "/connexion/"


@pytest.mark.parametrize(
    ("candidate", "reason"),
    [
        ("Court-1!", "trop court"),
        ("qwerty123456", "trop courant"),
        ("123456789012345", "uniquement des chiffres"),
        ("technicien.test", "trop proche de l'identifiant"),
    ],
)
def test_weak_passwords_are_refused(technicien, login_client, candidate, reason):
    client = login_client(technicien)
    response = _change(client, PASSWORD, candidate)
    assert response.status_code == 200, reason
    technicien.refresh_from_db()
    assert technicien.check_password(PASSWORD)


def test_the_rules_fit_in_one_line_and_a_refusal_says_which_one_is_missing(
    technicien, login_client
):
    """R-72 (D-548) : au téléphone, clavier ouvert, quatre règles cachaient la confirmation. La
    longueur écrite est celle des réglages."""
    (minimum,) = (
        rule["OPTIONS"]["min_length"]
        for rule in settings.AUTH_PASSWORD_VALIDATORS
        if rule["NAME"].endswith("MinimumLengthValidator")
    )
    client = login_client(technicien)
    help_text = re.compile(r'id="id_new_password1_helptext">(.*?)</div>', re.DOTALL)
    (shown,) = help_text.findall(client.get("/mot-de-passe/").content.decode())
    assert shown == f"{minimum} caractères au moins, pas un mot de passe courant."
    page = _change(client, PASSWORD, "Court-1!").content.decode()
    assert "Ce mot de passe est trop court." in page and shown in page


def test_provisional_password_cannot_be_kept_at_the_forced_change(make_user, login_client):
    user = make_user("nouveau.tech", role="technicien", must_change_password=True)
    client = login_client(user)
    response = _change(client, PASSWORD, PASSWORD)
    assert response.status_code == 200
    assert "doit être différent" in response.content.decode()
    user.refresh_from_db()
    assert user.must_change_password is True
    assert client.get("/").url == "/mot-de-passe/"
    assert not AuditEntry.objects.filter(action="account.password_change").exists()


def test_voluntary_change_also_refuses_the_current_password(technicien, login_client):
    response = _change(login_client(technicien), PASSWORD, PASSWORD)
    assert response.status_code == 200
    assert "doit être différent" in response.content.decode()


def test_a_chosen_change_can_be_left_a_forced_one_cannot(technicien, make_user, login_client):
    """D-368 : « Annuler » ramène au profil, comme le retour de l'en-tête ; avec un mot de passe
    provisoire, aucune autre page ne s'ouvre : ni l'un ni l'autre."""
    cancel = '<a class="button secondary" href="/profil/">Annuler</a>'
    page = login_client(technicien).get("/mot-de-passe/").content.decode()
    assert page.index("Enregistrer le mot de passe") < page.index(cancel)
    assert "autofocus" not in page  # le clavier du téléphone ne s'ouvre pas tout seul (A-F23)
    user = make_user("nouveau.tech", role="technicien", must_change_password=True)
    forced = login_client(user).get("/mot-de-passe/").content.decode()
    assert "Annuler" not in forced and 'class="back"' not in forced


def test_changing_password_keeps_the_current_session(technicien, login_client):
    client = login_client(technicien)
    assert _change(client, PASSWORD, NEW_PASSWORD).status_code == 302
    assert client.get("/").status_code == 200


def test_public_pages_stay_reachable_with_a_provisional_password(make_user, login_client):
    user = make_user("nouveau.tech", role="technicien", must_change_password=True)
    assert login_client(user).get("/healthz").status_code == 200
