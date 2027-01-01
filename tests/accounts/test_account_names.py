"""Nom de famille distinct de l'identifiant (D-372, D-373 ; captures de JP du 21.12.2026).

Un compte du dev partagé portait son identifiant dans le champ « Nom » : le planning affichait
« Prénom identifiant » et des initiales fausses. Le calcul est juste, c'est la saisie : libellé
« Nom de famille », refus d'un nom égal à l'identifiant (majuscules comprises : « Dupont » reste
permis avec l'identifiant « dupont »), ``autocomplete`` qui empêche un gestionnaire de mots de
passe de prendre le nom pour l'identifiant. Mêmes règles pour les comptes des sous-traitants.
Données fictives seulement.
"""

import pytest

from apps.accounts.forms import (
    NAME_IS_USERNAME,
    AccountCreateForm,
    AccountUpdateForm,
    propose_username,
)
from apps.accounts.models import Role, User
from apps.subcontractors.forms import SubcontractorCreateForm, SubcontractorForm
from tests.conftest import PASSWORD

pytestmark = pytest.mark.django_db


def _create(**changes) -> AccountCreateForm:
    data = {
        "username": "jdupont",
        "first_name": "Jean",
        "last_name": "Dupont",
        "role": Role.TECHNICIEN,
        "password1": PASSWORD,
        "password2": PASSWORD,
    }
    return AccountCreateForm(data=data | changes)


def _update(user: User, **changes) -> AccountUpdateForm:
    data = {"first_name": "Jean", "last_name": "Dupont", "role": Role.TECHNICIEN}
    return AccountUpdateForm(data=data | changes, instance=user)


@pytest.fixture
def jdupont() -> User:
    return User.objects.create_user(username="jdupont", password=PASSWORD, role=Role.TECHNICIEN)


# --- Création d'un compte ---------------------------------------------------------------


def test_the_create_form_asks_for_the_family_name_apart_from_the_username():
    form = AccountCreateForm()
    assert form.fields["last_name"].label == "Nom de famille"
    assert form.fields["username"].widget.attrs["autocomplete"] == "username"
    assert form.fields["first_name"].widget.attrs["autocomplete"] == "off"
    assert form.fields["last_name"].widget.attrs["autocomplete"] == "off"
    html = form.as_div()
    assert 'name="username"' in html and 'autocomplete="username"' in html


def test_a_family_name_equal_to_the_username_is_refused():
    form = _create(last_name="jdupont")
    assert not form.is_valid()
    assert form.errors["last_name"] == [NAME_IS_USERNAME]
    assert not User.objects.filter(username="jdupont").exists()


def test_the_check_uses_the_username_as_it_is_saved():
    """L'identifiant est enregistré en minuscules, sans espace : « JDupont » devient « jdupont »."""
    form = _create(username=" JDupont ", last_name="jdupont")
    assert not form.is_valid()
    assert form.errors["last_name"] == [NAME_IS_USERNAME]


def test_a_family_name_that_differs_only_by_its_capitals_is_allowed():
    form = _create(username="dupont", last_name="Dupont")
    assert form.is_valid(), form.errors
    user = form.save()
    assert (user.username, user.last_name) == ("dupont", "Dupont")


# --- Modification d'un compte -----------------------------------------------------------


def test_the_update_form_names_the_family_name(jdupont):
    form = AccountUpdateForm(instance=jdupont)
    assert form.fields["last_name"].label == "Nom de famille"
    assert form.fields["first_name"].widget.attrs["autocomplete"] == "off"
    assert form.fields["last_name"].widget.attrs["autocomplete"] == "off"


def test_the_update_form_refuses_the_username_as_family_name(jdupont):
    form = _update(jdupont, last_name="jdupont")
    assert not form.is_valid()
    assert form.errors["last_name"] == [NAME_IS_USERNAME]


def test_the_update_form_lets_the_wrong_name_be_corrected(jdupont):
    """Le compte mal saisi (nom = identifiant) se corrige par ce même formulaire."""
    jdupont.last_name = "jdupont"
    jdupont.save()
    form = _update(jdupont, last_name="Dupont")
    assert form.is_valid(), form.errors
    form.save()
    jdupont.refresh_from_db()
    assert jdupont.last_name == "Dupont"


# --- Comptes des sous-traitants ----------------------------------------------------------


def test_the_subcontractor_forms_ask_for_the_family_name():
    for form in (SubcontractorCreateForm(), SubcontractorForm()):
        assert form.fields["nom"].label == "Nom de famille"
        assert form.fields["prenom"].widget.attrs["autocomplete"] == "off"
        assert form.fields["nom"].widget.attrs["autocomplete"] == "off"
    username = SubcontractorCreateForm().fields["identifiant"]
    assert username.widget.attrs["autocomplete"] == "username"


def test_a_new_subcontractor_named_after_the_username_is_refused():
    form = SubcontractorCreateForm(
        data={"prenom": "Luc", "nom": "lmartin", "identifiant": "lmartin"}
    )
    assert not form.is_valid()
    assert form.errors["nom"] == [NAME_IS_USERNAME]
    capitals = SubcontractorCreateForm(
        data={"prenom": "Luc", "nom": "Martin", "identifiant": "martin"}
    )
    capitals.is_valid()
    assert "nom" not in capitals.errors


def test_a_subcontractor_edited_with_the_username_as_family_name_is_refused():
    form = SubcontractorForm(data={"prenom": "Luc", "nom": "lmartin"}, username="lmartin")
    assert not form.is_valid()
    assert form.errors["nom"] == [NAME_IS_USERNAME]
    fixed = SubcontractorForm(data={"prenom": "Luc", "nom": "Martin"}, username="lmartin")
    fixed.is_valid()
    assert "nom" not in fixed.errors


@pytest.mark.parametrize(
    ("first", "last", "expected"),
    [
        ("Lætitia", "Exemple", "laetitia.exemple"),
        ("Cœur", "Modèle", "coeur.modele"),
        ("Søren", "Exemple", "soren.exemple"),
    ],
)
def test_the_proposed_username_reads_ligatures(first, last, expected):
    """D-901 : « l-titia » pour « Lætitia »."""
    assert propose_username(first, last) == expected
