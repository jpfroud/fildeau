"""Mot de passe provisoire imposé et règles de mot de passe (FR-006, FR-008) ; attente après des
essais faux du mot de passe actuel (D-555) ; mot de passe provisoire valable 30 jours (D-556)."""

import re
from datetime import timedelta

import pytest
from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.db import connection
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts import waiting
from apps.accounts.forms import INVALID_LOGIN, PASSWORDS_DIFFER
from apps.accounts.models import User
from apps.core.models import AuditEntry
from tests import factories
from tests.accounts.conftest import CODE_URL
from tests.conftest import PASSWORD, post_login
from tests.locks import race

pytestmark = pytest.mark.django_db

NEW_PASSWORD = "Nouveau-Siphon-2027!"
WRONG = "Mauvais-Siphon-2027!"


def _change(client, old, new1, new2=None):
    return client.post(
        "/mot-de-passe/",
        {"old_password": old, "new_password1": new1, "new_password2": new2 or new1},
    )


def test_passwords_are_hashed_with_argon2(real_password_hashing, technicien):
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


def test_a_send_stopped_by_the_provisional_password_says_nothing_is_saved(
    make_user, login_client, bureau
):
    """D-912 : la page imposée le dit, et ce message garde la saisie (core/send_check.js)."""
    client = login_client(make_user("nouveau.tech", role="technicien", must_change_password=True))
    assert client.post("/mes-interventions/2026-0001/compte-rendu/").url == "/mot-de-passe/"
    page = client.get("/mot-de-passe/").content.decode()
    assert "Rien n&#x27;est enregistré : changez d&#x27;abord votre mot de passe" in page
    client.get("/comptes/")  # une page demandée n'est pas un envoi
    assert "Rien n&#x27;est enregistré" not in client.get("/mot-de-passe/").content.decode()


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


@pytest.mark.parametrize(
    ("new", "again", "under_new", "under_again"),
    [
        ("Court-1!", "Court-1!", ["trop court"], []),
        ("qwerty123456", "qwerty123456", ["trop courant"], []),
        (PASSWORD, PASSWORD, ["doit être différent"], []),
        (NEW_PASSWORD, WRONG, [], [PASSWORDS_DIFFER]),
        # Deux erreurs, chacune sous son champ, dites en une fois.
        ("Court-1!", WRONG, ["trop court"], [PASSWORDS_DIFFER]),
    ],
    ids=["trop court", "trop courant", "le même", "différents", "court et différents"],
)
def test_each_error_is_said_under_the_field_to_correct(
    technicien, login_client, new, again, under_new, under_again
):
    """R58-7 : « trop court » se lisait sous la confirmation, qui était juste."""
    form = _change(login_client(technicien), PASSWORD, new, again).context["form"]
    assert "old_password" not in form.errors and not form.non_field_errors()
    for name, expected in (("new_password1", under_new), ("new_password2", under_again)):
        told = list(form.errors.get(name, []))
        assert len(told) == len(expected), (name, told)
        assert all(text in line for text, line in zip(expected, told, strict=True)), told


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


# --- Essais faux du mot de passe actuel (D-555) ---------------------------------------------


def _wrong_tries(client, count=waiting.FREE_FAILURES):
    return [_change(client, WRONG, NEW_PASSWORD) for _ in range(count)]


def test_five_wrong_current_passwords_make_the_person_wait(technicien, login_client):
    """Comme pour les codes : pendant l'attente, le bon mot de passe n'est pas examiné."""
    client = login_client(technicien)
    responses = _wrong_tries(client)
    assert [response.status_code for response in responses] == [200, 200, 200, 200, 429]
    assert all("ancien mot de passe est incorrect" in r.content.decode() for r in responses)
    assert "réessayez après le" in responses[-1].content.decode()

    waiting_page = _change(client, PASSWORD, NEW_PASSWORD)
    assert waiting_page.status_code == 429
    assert "réessayez après le" in waiting_page.content.decode()
    assert "incorrect" not in waiting_page.content.decode()
    technicien.refresh_from_db()
    assert technicien.check_password(PASSWORD)
    assert technicien.password_failures == 5
    entries = AuditEntry.objects.filter(object_id=str(technicien.pk))
    assert entries.filter(action="auth.current_password_failed").count() == 5
    assert entries.filter(action="auth.current_password_throttled").count() == 1

    # Attente écoulée : le mot de passe change et le compteur repart de zéro.
    User.objects.filter(pk=technicien.pk).update(
        last_password_failure_at=timezone.now() - timedelta(minutes=16)
    )
    assert _change(client, PASSWORD, NEW_PASSWORD).status_code == 302
    technicien.refresh_from_db()
    assert technicien.check_password(NEW_PASSWORD)
    assert (technicien.password_failures, technicien.last_password_failure_at) == (0, None)


def test_a_wrong_new_password_is_not_a_wrong_try(technicien, login_client):
    client = login_client(technicien)
    _wrong_tries(client, 3)
    assert _change(client, PASSWORD, "court").status_code == 200
    technicien.refresh_from_db()
    assert technicien.password_failures == 0


def test_the_wait_for_the_current_password_touches_nothing_else(
    technicien, bureau, login_client, enroll
):
    """Ni la connexion, ni les codes, ni le compte d'une autre personne."""
    enrolled = enroll(technicien)
    _wrong_tries(login_client(technicien))
    assert _change(login_client(bureau), PASSWORD, NEW_PASSWORD).status_code == 302
    device = Client()
    assert post_login(device, technicien.username, PASSWORD).url == CODE_URL
    assert device.post(CODE_URL, {"code": enrolled.code()}).status_code == 302
    assert device.session[SESSION_KEY] == str(technicien.pk)


def test_a_new_provisional_password_ends_the_wait(technicien, login_client):
    _wrong_tries(login_client(technicien))
    technicien.refresh_from_db()
    technicien.set_provisional_password(NEW_PASSWORD)
    client = Client()
    assert post_login(client, technicien.username, NEW_PASSWORD).status_code == 302
    assert _change(client, NEW_PASSWORD, PASSWORD).status_code == 302


@pytest.mark.django_db(transaction=True)
def test_wrong_tries_sent_at_once_all_count(technicien):
    def one_try():
        return waiting.check_current_password(User.objects.get(pk=technicien.pk), WRONG).ok

    assert race(one_try, one_try) == {"first": False, "second": False}
    technicien.refresh_from_db()
    assert technicien.password_failures == 2


# --- Mot de passe provisoire valable 30 jours (D-556) ---------------------------------------

ENDED = (
    "Votre mot de passe provisoire n'est plus valable : il fallait le changer dans les 30 jours. "
    "Demandez-en un nouveau "
)
ASK_DIRECTION, ASK_OFFICE = f"{ENDED}à la Direction.", f"{ENDED}au bureau."


def _given(user, **ago):
    User.objects.filter(pk=user.pk).update(provisional_since=timezone.now() - timedelta(**ago))


@pytest.fixture
def newcomer(make_user):
    return make_user("nouveau.tech", role="technicien", must_change_password=True)


def test_a_provisional_password_opens_the_app_for_thirty_days(newcomer):
    _given(newcomer, days=29, hours=23)
    client = Client()
    assert post_login(client, newcomer.username, PASSWORD).status_code == 302
    assert _change(client, PASSWORD, NEW_PASSWORD).status_code == 302
    # Une fois changé, il n'a plus de fin.
    _given(newcomer, days=400)
    assert client.get("/").status_code == 200
    assert post_login(Client(), newcomer.username, NEW_PASSWORD).status_code == 302


def test_after_thirty_days_the_login_page_says_to_ask_for_a_new_one(newcomer):
    """Un employé le demande à la Direction, qui seule peut le lui donner (FR-006)."""
    _given(newcomer, days=30)
    client = Client()
    response = post_login(client, newcomer.username, PASSWORD)
    assert response.status_code == 403
    assert response.context["form"].non_field_errors() == [ASK_DIRECTION]
    assert "Demandez-en un nouveau à la Direction." in response.content.decode()
    assert SESSION_KEY not in client.session
    entry = AuditEntry.objects.get(action="auth.login_refused")
    assert (entry.object_id, entry.new_value) == (str(newcomer.pk), ASK_DIRECTION)


def test_a_subcontractor_asks_the_office_for_a_new_one(bureau):
    """Le bureau gère les sous-traitants et leurs mots de passe (D-300)."""
    sam = factories.subcontractor(
        factories.company(bureau), password=PASSWORD, must_change_password=True
    )
    _given(sam, days=30)
    response = post_login(Client(), sam.username, PASSWORD)
    assert response.status_code == 403
    assert response.context["form"].non_field_errors() == [ASK_OFFICE]
    assert "Demandez-en un nouveau au bureau." in response.content.decode()


def test_a_wrong_password_says_nothing_about_the_account(newcomer):
    """La même page pour un mot de passe faux et pour un compte qui n'existe pas."""
    _given(newcomer, days=30)
    for username in (newcomer.username, "personne.test"):
        response = post_login(Client(), username, WRONG)
        assert response.status_code == 200
        assert response.context["form"].non_field_errors() == [INVALID_LOGIN]


def test_a_new_provisional_password_starts_thirty_new_days(newcomer):
    _given(newcomer, days=31)
    newcomer.refresh_from_db()
    newcomer.set_provisional_password(NEW_PASSWORD)
    assert not newcomer.provisional_ended
    assert post_login(Client(), newcomer.username, NEW_PASSWORD).status_code == 302


def test_a_session_ends_with_its_provisional_password(newcomer, login_client):
    client = login_client(newcomer)
    assert client.get("/mot-de-passe/").status_code == 200
    _given(newcomer, days=30)
    response = client.get("/mot-de-passe/", follow=True)
    assert response.redirect_chain[0][0].startswith("/connexion/")
    assert [str(message) for message in response.context["messages"]] == [ASK_DIRECTION]
    assert SESSION_KEY not in client.session


def test_a_login_waiting_for_its_code_ends_with_the_provisional_password(newcomer, enroll):
    enrolled = enroll(newcomer)
    client = Client()
    assert post_login(client, newcomer.username, PASSWORD).url == CODE_URL
    _given(newcomer, days=30)
    response = client.post(CODE_URL, {"code": enrolled.code()}, follow=True)
    assert response.redirect_chain[0] == ("/connexion/", 302)
    assert [str(message) for message in response.context["messages"]] == [ASK_DIRECTION]
    assert SESSION_KEY not in client.session


def test_the_office_sees_until_when_a_provisional_password_works(
    newcomer, technicien, direction, bureau, login_client
):
    client = login_client(direction)
    page = client.get(reverse("accounts:detail", args=[newcomer.pk])).content.decode()
    until = timezone.localtime(timezone.now() + timedelta(days=30))
    rule = f"à changer à la première connexion, avant le {until:%d.%m.%Y}</span>"
    assert f'status--wraps">{rule}' in page
    _given(newcomer, days=30)
    page = client.get(reverse("accounts:detail", args=[newcomer.pk])).content.decode()
    assert "Plus valable" in page and "Donnez-en un nouveau" in page
    page = client.get(reverse("accounts:detail", args=[technicien.pk])).content.decode()
    assert "Mot de passe provisoire" not in page

    sam = factories.subcontractor(factories.company(bureau), must_change_password=True)
    page = login_client(bureau).get(reverse("subcontractors:detail", args=[sam.pk]))
    text = page.content.decode()
    assert "Mot de passe provisoire" in text
    assert "à changer à la première connexion, avant le" in text


def test_the_database_dates_an_account_written_without_the_new_columns(technicien):
    """Pendant un déploiement, la version précédente crée des comptes sans ces colonnes."""
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO accounts_user (username, password, role, first_name, last_name, email,"
            " is_superuser, is_staff, is_active, is_field_worker, must_change_password,"
            " date_joined) SELECT 'ancien.test', password, role, first_name, last_name, email,"
            " is_superuser, is_staff, is_active, is_field_worker, true, date_joined"
            " FROM accounts_user WHERE id = %s",
            [technicien.pk],
        )
    created = User.objects.get(username="ancien.test")
    assert abs(timezone.now() - created.provisional_since) < timedelta(minutes=1)
    assert (created.password_failures, created.last_password_failure_at) == (0, None)
    assert not created.provisional_ended
