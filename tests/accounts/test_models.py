import pytest
from django.db import IntegrityError, transaction

from apps.accounts.models import Role, User


@pytest.mark.django_db
def test_username_is_stored_lowercase_and_unique():
    user = User.objects.create_user(username="  Jean.Dupont ", password="x", role=Role.BUREAU)
    assert user.username == "jean.dupont"
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user(username="JEAN.DUPONT", password="x", role=Role.BUREAU)


@pytest.mark.django_db
def test_lookup_by_username_ignores_case():
    User.objects.create_user(username="marie", password="x", role=Role.BUREAU)
    assert User.objects.get_by_natural_key("Marie").username == "marie"


@pytest.mark.django_db
def test_role_is_required_by_the_database():
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(username="sans.role", role="")


@pytest.mark.django_db
def test_lowercase_username_is_enforced_by_the_database():
    user = User.objects.create_user(username="minuscule", password="x", role=Role.BUREAU)
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.filter(pk=user.pk).update(username="Majuscule")


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("role", "expected"),
    [(Role.TECHNICIEN, True), (Role.BUREAU, False), (Role.DIRECTION, False)],
)
def test_field_worker_defaults_to_true_for_technicians_only(role, expected):
    user = User.objects.create_user(username=f"u-{role}", password="x", role=role)
    assert user.is_field_worker is expected


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("role", "field_worker", "policy", "allowed"),
    [
        (Role.DIRECTION, False, "direction", True),
        (Role.BUREAU, False, "direction", False),
        (Role.TECHNICIEN, True, "direction", False),
        (Role.DIRECTION, False, "office", True),
        (Role.BUREAU, False, "office", True),
        (Role.TECHNICIEN, True, "office", False),
        (Role.TECHNICIEN, True, "field", True),
        (Role.BUREAU, False, "field", False),
        (Role.DIRECTION, True, "field", True),
        # Ouvrir une pièce jointe (L2) : le bureau, ou un intervenant (filtre par objet ensuite).
        (Role.BUREAU, False, "office_or_field", True),
        (Role.DIRECTION, False, "office_or_field", True),
        (Role.TECHNICIEN, True, "office_or_field", True),
        (Role.TECHNICIEN, False, "office_or_field", False),
        (Role.TECHNICIEN, True, "authenticated", True),
        (Role.DIRECTION, False, "inconnue", False),
        # Lot F11 (D-306) : « worksite » répond comme « office_or_field » pour les employés ;
        # « subcontractor » leur est fermée (les lignes du sous-traitant sont dans
        # tests/subcontractors/test_policies.py : il lui faut une entreprise).
        (Role.BUREAU, False, "worksite", True),
        (Role.DIRECTION, False, "worksite", True),
        (Role.TECHNICIEN, True, "worksite", True),
        (Role.TECHNICIEN, False, "worksite", False),
        (Role.DIRECTION, False, "subcontractor", False),
        (Role.BUREAU, False, "subcontractor", False),
        (Role.TECHNICIEN, True, "subcontractor", False),
    ],
)
def test_allows_checks_role_server_side(role, field_worker, policy, allowed):
    user = User.objects.create_user(
        username="u", password="x", role=role, is_field_worker=field_worker
    )
    assert user.allows(policy) is allowed


@pytest.mark.django_db
def test_inactive_account_is_allowed_nothing():
    user = User.objects.create_user(
        username="ancien", password="x", role=Role.DIRECTION, is_active=False
    )
    assert not user.allows("authenticated")
    assert not user.allows("direction")


@pytest.mark.django_db
def test_display_name_falls_back_to_username():
    user = User.objects.create_user(username="sans.nom", password="x", role=Role.BUREAU)
    assert user.display_name == "sans.nom"
    user.first_name, user.last_name = "Ana", "Nom"
    assert user.display_name == "Ana Nom"
