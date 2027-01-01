"""Gestion des comptes par la Direction (FR-003, FR-004, FR-006, FR-010)."""

from datetime import datetime

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.core.models import AuditEntry
from tests.conftest import PASSWORD

pytestmark = pytest.mark.django_db

User = get_user_model()
PROVISIONAL = "Provisoire-Vanne-2026!"


def _create(client, *, path="/employes/nouveau/", **overrides):
    data = {
        "username": "Nouveau.Tech",
        "first_name": "Noa",
        "last_name": "Nouveau",
        "role": "technicien",
        "password1": PROVISIONAL,
        "password2": PROVISIONAL,
    }
    data.update(overrides)
    return client.post(path, data)


def _audit_text() -> str:
    return " ".join(
        f"{e.action} {e.object_id} {e.field} {e.old_value} {e.new_value}"
        for e in AuditEntry.objects.all()
    )


@pytest.mark.parametrize(
    "path",
    [
        "/comptes/",
        "/comptes/nouveau/",
        "/employes/nouveau/",
        "/comptes/{pk}/",
        "/comptes/{pk}/mot-de-passe/",
    ],
)
@pytest.mark.parametrize("role_fixture", ["bureau", "technicien"])
def test_account_pages_are_refused_to_other_roles(request, login_client, path, role_fixture):
    user = request.getfixturevalue(role_fixture)
    response = login_client(user).get(path.format(pk=user.pk))
    assert response.status_code == 403
    assert "Accès refusé" in response.content.decode()


@pytest.mark.parametrize(
    "action", ["desactiver", "reactiver", "mot-de-passe", "fermer-sessions", "debloquer"]
)
def test_account_actions_are_refused_to_the_office(bureau, technicien, login_client, action):
    response = login_client(bureau).post(f"/comptes/{technicien.pk}/{action}/")
    assert response.status_code == 403
    technicien.refresh_from_db()
    assert technicien.is_active
    assert technicien.sessions_revoked_at is None


def test_direction_sees_the_account_list(direction, technicien, login_client):
    # L'ancienne liste des comptes est devenue la page « Employés » (lot F4, D-180).
    response = login_client(direction).get("/comptes/", follow=True)
    assert response.redirect_chain == [("/employes/", 302)]
    assert response.status_code == 200
    content = response.content.decode()
    assert technicien.display_name in content
    # Rangées de la maquette s1-16 (D-201) : l'identifiant est dans « Compte et accès ».
    assert "technicien.test" not in content
    # Page « Employés » de la maquette (D-141) : créer un compte, c'est ajouter un employé.
    assert "Ajouter un employé" in content


def test_account_page_shows_the_last_login(direction, technicien, login_client):
    # La dernière connexion a quitté la liste « Employés » (maquette s1-16, D-201).
    client = login_client(direction)
    page = client.get(f"/comptes/{technicien.pk}/").content.decode()
    assert "<dt>Identifiant</dt><dd>technicien.test</dd>" in page
    assert "<dt>Dernière connexion</dt><dd>aucune</dd>" in page
    technicien.last_login = timezone.make_aware(datetime(2026, 12, 15, 21, 10))
    technicien.save(update_fields=["last_login"])
    page = client.get(f"/comptes/{technicien.pk}/").content.decode()
    assert "<dt>Dernière connexion</dt><dd>le 15.12.2026 à 21:10</dd>" in page


def test_the_account_page_says_who_and_in_plain_words(direction, technicien, login_client):
    """E-G5, E-F10 (D-427) : le nom et l'état sous le titre, « pas activée (facultative) » au lieu
    de « Facultative », sans la recherche générale."""
    client = login_client(direction)
    page = client.get(f"/comptes/{technicien.pk}/").content.decode()
    head = page[page.index('<div class="page-head">') : page.index('<div class="emp-two">')]
    assert technicien.display_name in head and ">Actif</span>" in head
    assert "Pas activée (facultative)" in page
    assert 'role="search"' not in page
    assert "Déconnecter tous ses appareils" in page
    technicien.is_active = False
    technicien.save(update_fields=["is_active"])
    page = client.get(f"/comptes/{technicien.pk}/").content.decode()
    assert '<span class="status status--off">Désactivé</span>' in page
    # Un compte désactivé n'est ouvert nulle part : rien à déconnecter.
    assert "Déconnecter tous ses appareils" not in page


def test_the_account_keeps_a_name(direction, technicien, login_client):
    """D-427 : un nom vidé ferait lire l'identifiant partout. La page le dit sous chaque champ et
    garde en tête le nom enregistré."""
    client = login_client(direction)
    named = technicien.display_name
    sent = {"first_name": " ", "last_name": "", "role": "technicien"}
    response = client.post(f"/comptes/{technicien.pk}/", sent)
    page = response.content.decode()
    assert response.status_code == 200
    assert "Indiquez le prénom." in page and "Indiquez le nom de famille." in page
    head = page[page.index('<div class="page-head">') : page.index('<div class="emp-two">')]
    assert named in head and technicien.username not in head
    technicien.refresh_from_db()
    assert technicien.display_name == named


def test_the_former_creation_address_leads_to_the_new_page(direction, login_client):
    """D-427, D-071 : « Ajouter un employé » a changé d'adresse. Un envoi parti d'une page ouverte
    avant la mise à jour suit avec toute sa saisie."""
    client = login_client(direction)
    response = client.get("/comptes/nouveau/")
    assert (response.status_code, response.url) == (302, "/employes/nouveau/")
    response = _create(client, path="/comptes/nouveau/")
    assert (response.status_code, response.url) == (307, "/employes/nouveau/")
    assert not User.objects.filter(username="nouveau.tech").exists()
    client.post(
        "/comptes/nouveau/",
        {
            "username": "nouveau.tech",
            "first_name": "Noa",
            "last_name": "Nouveau",
            "role": "technicien",
            "password1": PROVISIONAL,
            "password2": PROVISIONAL,
        },
        follow=True,
    )
    assert User.objects.get(username="nouveau.tech").check_password(PROVISIONAL)


def test_create_technician_with_provisional_password(direction, login_client):
    response = _create(login_client(direction))
    assert response.status_code == 302
    created = User.objects.get(username="nouveau.tech")
    # Sa fiche d'employé est créée avec le compte ; on la complète ensuite (lot F4).
    assert response.url == f"/employes/{created.pk}/"
    assert created.employee.activity_rate == 100
    assert created.role == "technicien"
    assert created.is_field_worker is True
    assert created.must_change_password is True
    assert created.check_password(PROVISIONAL)
    entry = AuditEntry.objects.get(action="account.create")
    assert entry.actor == direction
    assert entry.object_id == str(created.pk)
    assert PROVISIONAL not in _audit_text()


def test_office_account_is_not_a_field_worker_by_default(direction, login_client):
    _create(login_client(direction), username="nouveau.bureau", role="bureau")
    assert User.objects.get(username="nouveau.bureau").is_field_worker is False


def test_role_choice_has_no_empty_entry_and_starts_on_technician(
    direction, technicien, login_client
):
    """D-168 : plus de « --------- » ; le rôle qui a le moins de droits proposé d'avance."""
    client = login_client(direction)
    create = client.get("/employes/nouveau/").content.decode()
    assert "---------" not in create
    assert '<option value="technicien" selected>' in create
    detail = client.get(f"/comptes/{technicien.pk}/").content.decode()
    assert "---------" not in detail
    assert _create(client, role="").status_code == 200
    assert not User.objects.filter(username="nouveau.tech").exists()


def test_office_cannot_create_an_account(bureau, login_client):
    response = _create(login_client(bureau))
    assert response.status_code == 403
    assert not User.objects.filter(username="nouveau.tech").exists()


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"username": "TECHNICIEN.test"}, "Cet identifiant existe déjà."),
        ({"password2": "Autre-Vanne-2026!"}, "Les deux mots de passe ne sont pas les mêmes."),
        ({"password1": "court", "password2": "court"}, "trop court"),
        ({"role": "patron"}, "Sélectionnez un choix valide"),
    ],
)
def test_invalid_account_creation_is_refused(
    direction, technicien, login_client, overrides, message
):
    count = User.objects.count()
    response = _create(login_client(direction), **overrides)
    assert response.status_code == 200
    assert message in response.content.decode()
    assert User.objects.count() == count


def test_role_change_is_logged_with_before_and_after(direction, bureau, login_client):
    response = login_client(direction).post(
        f"/comptes/{bureau.pk}/",
        {"first_name": "Basile", "last_name": "Bureau", "role": "direction"},
    )
    assert response.status_code == 302
    bureau.refresh_from_db()
    assert bureau.role == "direction"
    entry = AuditEntry.objects.get(action="account.role_change")
    assert (entry.field, entry.old_value, entry.new_value) == ("role", "bureau", "direction")
    assert entry.actor == direction


@pytest.mark.parametrize("role", ["bureau", "direction"])
def test_an_office_role_is_used_after_a_new_login(direction, technicien, login_client, role):
    """D-551 : le nouveau rôle s'ouvre par une connexion, qui suit les règles du bureau ; la
    page le dit avant et après le changement."""
    phone, client = login_client(technicien), login_client(direction)
    page = client.get(f"/comptes/{technicien.pk}/").content.decode()
    assert "déconnecte la personne de tous ses appareils" in page
    page = client.post(
        f"/comptes/{technicien.pk}/",
        {"first_name": "Tom", "last_name": "Terrain", "role": role, "is_field_worker": "on"},
        follow=True,
    ).content.decode()
    assert "Compte enregistré et sessions fermées." in page
    response = phone.get("/")
    assert response.status_code == 302 and response.url.startswith("/connexion/")
    technicien.refresh_from_db()
    assert technicien.role == role
    assert login_client(technicien).get("/interventions/").status_code == 200


@pytest.mark.parametrize(
    "changes",
    [{"role": "technicien"}, {"role": "bureau", "first_name": "Bastien"}],
    ids=["moins de droits", "même rôle"],
)
def test_other_account_changes_keep_the_sessions(direction, bureau, login_client, changes):
    desk = login_client(bureau)
    page = login_client(direction).post(
        f"/comptes/{bureau.pk}/",
        {"first_name": "Basile", "last_name": "Bureau", **changes},
        follow=True,
    )
    assert "Compte enregistré." in page.content.decode()
    assert desk.get("/").status_code == 200


def test_field_worker_flag_can_be_changed(direction, bureau, login_client):
    login_client(direction).post(
        f"/comptes/{bureau.pk}/",
        {"first_name": "Basile", "last_name": "Bureau", "role": "bureau", "is_field_worker": "on"},
    )
    bureau.refresh_from_db()
    assert bureau.is_field_worker is True
    assert AuditEntry.objects.filter(action="account.update", field="is_field_worker").exists()


def test_direction_cannot_change_its_own_role(direction, login_client):
    client = login_client(direction)
    client.post(
        f"/comptes/{direction.pk}/",
        {"first_name": "Dana", "last_name": "Direction", "role": "technicien"},
    )
    direction.refresh_from_db()
    assert direction.role == "direction"
    assert not AuditEntry.objects.filter(action="account.role_change").exists()


def test_deactivation_blocks_login_and_open_sessions(direction, technicien, login_client):
    technician_client = login_client(technicien)
    response = login_client(direction).post(f"/comptes/{technicien.pk}/desactiver/")
    assert response.status_code == 302
    technicien.refresh_from_db()
    assert technicien.is_active is False
    assert technicien.sessions_revoked_at is not None
    assert technician_client.get("/").status_code == 302
    assert AuditEntry.objects.filter(action="account.deactivate").count() == 1


def test_direction_cannot_deactivate_itself(direction, login_client):
    client = login_client(direction)
    response = client.post(f"/comptes/{direction.pk}/desactiver/", follow=True)
    direction.refresh_from_db()
    assert direction.is_active is True
    assert "Vous ne pouvez pas désactiver votre propre compte." in response.content.decode()


def test_reactivation(direction, technicien, login_client):
    technicien.is_active = False
    technicien.save()
    login_client(direction).post(f"/comptes/{technicien.pk}/reactiver/")
    technicien.refresh_from_db()
    assert technicien.is_active is True
    assert AuditEntry.objects.filter(action="account.reactivate").count() == 1


@pytest.mark.parametrize("method", ["get", "post"])
def test_my_own_password_never_changes_without_the_current_one(direction, login_client, method):
    """D-882 : la page du mot de passe provisoire renvoie à « Changer mon mot de passe »."""
    client = login_client(direction)
    before = direction.password
    response = getattr(client, method)(
        f"/comptes/{direction.pk}/mot-de-passe/",
        {"password1": PROVISIONAL, "password2": PROVISIONAL},
    )
    assert response.status_code == 302 and response.url == "/mot-de-passe/"
    assert "avec votre mot de passe actuel" in client.get(response.url).content.decode()
    direction.refresh_from_db()
    assert direction.password == before
    assert not AuditEntry.objects.filter(action="account.password_reset").exists()


def test_my_own_account_page_leads_to_my_password_change(direction, technicien, login_client):
    client = login_client(direction)
    mine = client.get(f"/comptes/{direction.pk}/").content.decode()
    assert "Nouveau mot de passe provisoire" not in mine and 'href="/mot-de-passe/"' in mine
    other = client.get(f"/comptes/{technicien.pk}/").content.decode()
    assert f'href="/comptes/{technicien.pk}/mot-de-passe/"' in other


def test_password_reset_forces_a_change_and_closes_sessions(direction, technicien, login_client):
    technician_client = login_client(technicien)
    client = login_client(direction)
    assert client.get(f"/comptes/{technicien.pk}/mot-de-passe/").status_code == 200
    response = client.post(
        f"/comptes/{technicien.pk}/mot-de-passe/",
        {"password1": PROVISIONAL, "password2": PROVISIONAL},
    )
    assert response.status_code == 302
    technicien.refresh_from_db()
    assert technicien.check_password(PROVISIONAL)
    assert technicien.must_change_password is True
    assert technician_client.get("/").status_code == 302
    assert AuditEntry.objects.filter(action="account.password_reset").count() == 1
    assert PROVISIONAL not in _audit_text()
    assert PASSWORD not in _audit_text()


def test_weak_reset_password_is_refused(direction, technicien, login_client):
    response = login_client(direction).post(
        f"/comptes/{technicien.pk}/mot-de-passe/",
        {"password1": "court", "password2": "court"},
    )
    assert response.status_code == 200
    technicien.refresh_from_db()
    assert technicien.check_password(PASSWORD)


@pytest.mark.parametrize("opened", ["reset", "create"])
def test_a_provisional_password_tells_each_error_under_its_field(
    direction, technicien, login_client, opened
):
    """R58-7 : les deux erreurs en une fois, comme « Changer mon mot de passe »."""
    client, typed = login_client(direction), {"password1": "court", "password2": "autre"}
    if opened == "reset":
        response = client.post(f"/comptes/{technicien.pk}/mot-de-passe/", typed)
    else:
        response = _create(client, **typed)
    errors = response.context["form"].errors
    assert "trop court" in errors["password1"][0]
    assert errors["password2"] == ["Les deux mots de passe ne sont pas les mêmes."]


def test_close_sessions(direction, technicien, login_client):
    technician_client = login_client(technicien)
    response = login_client(direction).post(f"/comptes/{technicien.pk}/fermer-sessions/")
    assert response.status_code == 302
    assert technician_client.get("/").status_code == 302
    assert AuditEntry.objects.filter(action="account.sessions_closed").count() == 1


@pytest.mark.parametrize("action", ["desactiver", "reactiver", "fermer-sessions"])
def test_state_changing_actions_require_post(direction, technicien, login_client, action):
    response = login_client(direction).get(f"/comptes/{technicien.pk}/{action}/")
    assert response.status_code == 405


def test_unknown_account_returns_404(direction, login_client):
    assert login_client(direction).get("/comptes/999999/").status_code == 404
