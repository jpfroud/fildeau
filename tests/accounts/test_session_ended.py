"""Une session qui finit pendant que la personne travaille (recette R58-6, D-722) : la page de
connexion dit pourquoi, une fois, et plus rien ne se dit une fois connecté. Un compte désactivé
l'apprend après son mot de passe juste seulement. Données fictives."""

import pytest
from django.contrib.auth import SESSION_KEY
from django.contrib.auth.hashers import Argon2PasswordHasher
from django.test import Client
from django.urls import reverse

from apps.accounts.auth import ClosedAccountBackend
from apps.accounts.forms import INVALID_LOGIN
from apps.accounts.middleware import SESSION_ENDED
from apps.accounts.models import User
from apps.core.models import AuditEntry
from tests import factories
from tests.accounts.conftest import CODE_URL
from tests.conftest import LOGIN_URL, PASSWORD, post_login

pytestmark = pytest.mark.django_db

CLOSED = "Ce compte est désactivé\u00a0: demandez à la Direction."
OTHER_PASSWORD = "Nouveau-Siphon-2027!"
WRONG = "Mauvais-Siphon-2027!"
BELL = {"HTTP_ACCEPT": "application/json"}


def _said(response) -> list[str]:
    return [str(message) for message in response.context["messages"]]


def _deactivate(user) -> None:
    user.is_active = False
    user.close_sessions("is_active")


def _reactivate(user) -> None:
    User.objects.filter(pk=user.pk).update(is_active=True)


def _new_password(user) -> None:
    user.set_provisional_password(OTHER_PASSWORD)


ENDINGS = {
    "compte désactivé": _deactivate,
    "sessions fermées": lambda user: user.close_sessions(),
    "mot de passe réinitialisé": _new_password,
}


@pytest.fixture(params=ENDINGS.values(), ids=ENDINGS)
def end(request):
    return request.param


# La page de connexion dit pourquoi --------------------------------------------------------------


def test_the_login_page_says_that_the_session_is_over(end, technicien, login_client):
    client = login_client(technicien)
    assert client.get("/profil/").status_code == 200
    end(technicien)
    page = client.get("/profil/", follow=True)
    assert page.redirect_chain == [(f"{LOGIN_URL}?next=/profil/", 302)]
    assert _said(page) == [SESSION_ENDED]
    assert SESSION_KEY not in client.session
    # Dit une fois : la page rechargée se tait.
    assert _said(client.get(LOGIN_URL)) == []


def test_the_bell_read_first_does_not_swallow_the_reason(end, technicien, login_client):
    """La cloche se relit toutes les minutes : c'est souvent elle qui trouve la session finie."""
    client = login_client(technicien)
    end(technicien)
    assert client.get(reverse("notifications:bell"), **BELL).status_code == 302
    assert _said(client.get("/", follow=True)) == [SESSION_ENDED]


def test_a_part_of_a_page_never_receives_the_login_page(end, bureau, login_client):
    """HTMX suivrait la redirection : la page de connexion s'écrivait dans la liste des
    propositions, et sa phrase était perdue. HX-Redirect y mène, comme pour un envoi (D-040)."""
    client = login_client(bureau)
    form = reverse("interventions:create")
    end(bureau)
    response = client.get(
        reverse("directory:suggest", args=["demandeurs"]),
        {"requester_q": "Régie"},
        headers={"HX-Request": "true", "HX-Current-URL": f"http://testserver{form}"},
    )
    assert response["HX-Redirect"] == f"{LOGIN_URL}?next={form}"
    assert response.content == b""
    assert _said(client.get(response["HX-Redirect"])) == [SESSION_ENDED]


def test_a_part_of_a_page_asked_without_account_goes_to_the_login_page_too():
    """Session oubliée par le navigateur (sept jours sans l'utiliser) : rien à dire, même chemin."""
    response = Client().get("/profil/", headers={"HX-Request": "true"})
    assert response["HX-Redirect"] == f"{LOGIN_URL}?next=/profil/"


def test_going_back_in_the_browser_shows_the_whole_login_page():
    """Au retour en arrière, HTMX remplace toute la page et ne lit pas HX-Redirect : vide, elle
    resterait blanche."""
    back = {"HX-Request": "true", "HX-History-Restore-Request": "true"}
    response = Client().get("/profil/", headers=back)
    assert (response.status_code, response.url) == (302, f"{LOGIN_URL}?next=/profil/")


def test_a_person_who_logs_out_or_never_came_reads_nothing(technicien, login_client):
    client = login_client(technicien)
    assert _said(client.post("/deconnexion/", follow=True)) == []
    assert _said(client.get("/", follow=True)) == []
    assert _said(Client().get("/", follow=True)) == []


# Plus rien une fois connecté --------------------------------------------------------------------


def _log_in(client, user, password=PASSWORD):
    return client.post(LOGIN_URL, {"username": user.username, "password": password}, follow=True)


def test_an_account_reactivated_reads_nothing_once_back(technicien, login_client):
    """Désactivé par erreur puis réactivé : « Mon planning » disait « Votre session a expiré »."""
    client = login_client(technicien)
    _deactivate(technicien)
    client.get("/", follow=True)
    _reactivate(technicien)
    page = _log_in(client, technicien)
    assert page.redirect_chain == [("/", 302)]
    assert _said(page) == []


def test_a_login_page_opened_before_the_end_says_nothing_too_late(technicien, login_client):
    """La page de connexion était déjà là : l'envoi lui-même trouve l'ancienne session."""
    client = login_client(technicien)
    technicien.close_sessions()
    page = _log_in(client, technicien)
    assert page.redirect_chain == [("/", 302)]
    assert _said(page) == []


def test_the_code_page_says_nothing_too_late_either(bureau, enroll, login_client):
    enroll(bureau)
    client = login_client(bureau)
    bureau.close_sessions()
    page = _log_in(client, bureau)
    assert page.redirect_chain == [(CODE_URL, 302)]
    assert _said(page) == []


def test_a_wrong_password_keeps_the_reason_on_the_login_page(technicien, login_client):
    client = login_client(technicien)
    technicien.close_sessions()
    page = _log_in(client, technicien, WRONG)
    assert page.context["form"].non_field_errors() == [INVALID_LOGIN]
    assert _said(page) == [SESSION_ENDED]


# Un compte désactivé, après son mot de passe ------------------------------------------------------


def test_the_right_password_of_a_deactivated_account_says_whom_to_ask(technicien):
    _deactivate(technicien)
    client = Client()
    response = post_login(client, technicien.username, PASSWORD)
    assert response.status_code == 403
    assert response.context["form"].non_field_errors() == [CLOSED]
    assert SESSION_KEY not in client.session
    entry = AuditEntry.objects.get(action="auth.login_refused")
    assert (entry.object_id, entry.new_value) == (str(technicien.pk), CLOSED)
    assert not AuditEntry.objects.filter(action="auth.login").exists()


def test_a_deactivated_subcontractor_asks_the_office(bureau):
    """Le bureau gère les sous-traitants (D-300)."""
    sam = factories.subcontractor(factories.company(bureau), password=PASSWORD)
    _deactivate(sam)
    response = post_login(Client(), sam.username, PASSWORD)
    asked = ["Ce compte est désactivé\u00a0: demandez au bureau."]
    assert response.context["form"].non_field_errors() == asked


@pytest.fixture
def checks(real_password_hashing, monkeypatch):
    """Vérifications du mot de passe faites par le serveur : chacune prend du temps, donc un compte
    qui en demanderait une de plus ou de moins se reconnaîtrait à la durée."""
    done = []
    for name in ("verify", "encode"):
        real = getattr(Argon2PasswordHasher, name)

        def counted(self, *args, _real=real, _name=name, **kwargs):
            done.append(_name)
            return _real(self, *args, **kwargs)

        monkeypatch.setattr(Argon2PasswordHasher, name, counted)
    return done


def test_a_wrong_password_says_nothing_about_a_deactivated_account(make_user, technicien, checks):
    """Même page et même travail pour un compte désactivé, un compte ouvert et aucun compte."""
    closed = make_user("ancien.tech", role="technicien")
    _deactivate(closed)
    for username in (closed.username, technicien.username, "personne.test"):
        checks.clear()
        response = post_login(Client(), username, WRONG)
        assert response.status_code == 200
        assert response.context["form"].non_field_errors() == [INVALID_LOGIN]
        assert len(checks) == 1, username
    assert not AuditEntry.objects.filter(action="auth.login_refused").exists()


def test_wrong_passwords_block_a_deactivated_account_like_any_other(technicien):
    _deactivate(technicien)
    for _ in range(4):
        assert post_login(Client(), technicien.username, WRONG).status_code == 200
    assert post_login(Client(), technicien.username, WRONG).status_code == 429
    # Pendant le blocage, le mot de passe juste n'est pas examiné : rien n'est dit.
    response = post_login(Client(), technicien.username, PASSWORD)
    assert response.status_code == 429
    assert CLOSED not in response.content.decode()
    assert not AuditEntry.objects.filter(action="auth.login_refused").exists()


def test_his_right_password_never_blocks_him(technicien):
    """Il essaie dix fois, puis son compte est réactivé : il entre aussitôt."""
    _deactivate(technicien)
    for _ in range(10):
        assert post_login(Client(), technicien.username, PASSWORD).status_code == 403
    _reactivate(technicien)
    assert post_login(Client(), technicien.username, PASSWORD).status_code == 302


def test_the_backend_opens_no_session_and_ignores_incomplete_calls(technicien):
    _deactivate(technicien)
    backend = ClosedAccountBackend()
    assert not hasattr(backend, "get_user")
    assert backend.authenticate(None) is None
    assert backend.authenticate(None, username=technicien.username) is None
    assert backend.authenticate(None, username="", password=PASSWORD) is None
