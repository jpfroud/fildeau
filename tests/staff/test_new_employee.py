"""« Ajouter un employé » : la personne et sa connexion d'une page (E-G11, D-427). Données
fictives."""

from datetime import date
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.accounts.forms import propose_username
from apps.core.models import AuditEntry
from apps.staff.models import Employee

pytestmark = pytest.mark.django_db

User = get_user_model()
PROVISIONAL = "Provisoire-Vanne-2026!"
PERSON = {
    "first_name": "Élodie",
    "last_name": "de la Fontaine",
    "job_title": "  Monteuse   sanitaire ",
    "work_phone": "+41 22 000 00 00",
    "work_email": "elodie@exemple.test",
    "start_date": "2027-01-04",
    "role": "technicien",
    "username": "",
    "password1": PROVISIONAL,
    "password2": PROVISIONAL,
}


@pytest.fixture
def client(login_client, direction):
    return login_client(direction)


def _add(client, **changes):
    return client.post(reverse("staff:new"), PERSON | changes)


def test_the_person_and_the_connection_are_added_together(client, direction):
    response = _add(client)
    account = User.objects.get(username="elodie.de-la-fontaine")
    assert response.url == reverse("staff:detail", args=[account.pk])
    assert account.display_name == "Élodie de la Fontaine"
    assert account.must_change_password and account.is_field_worker
    assert account.check_password(PROVISIONAL)
    card = Employee.objects.get(user=account)
    assert (card.job_title, card.work_phone, card.work_email, card.start_date) == (
        "Monteuse sanitaire",
        "+41 22 000 00 00",
        "elodie@exemple.test",
        date(2027, 1, 4),
    )
    assert card.activity_rate == 100
    entries = AuditEntry.objects.filter(object_id=str(account.pk))
    assert {entry.action for entry in entries} == {"account.create", "employee.update"}
    assert {entry.actor for entry in entries} == {direction}
    journal = " ".join(f"{entry.old_value} {entry.new_value}" for entry in entries)
    for private in (PROVISIONAL, "000 00 00", "elodie@exemple.test"):
        assert private not in journal, private
    page = client.get(response.url).content.decode()
    assert "Compte « elodie.de-la-fontaine » créé." in page
    assert "Monteuse sanitaire" in page and "04.01.2027" in page


def test_only_the_names_the_role_and_the_password_are_needed(client):
    empty = dict.fromkeys(("job_title", "work_phone", "work_email", "start_date"), "")
    _add(client, **empty, role="bureau")
    account = User.objects.get(username="elodie.de-la-fontaine")
    assert account.role == "bureau" and not account.is_field_worker
    assert not AuditEntry.objects.filter(action="employee.update").exists()


def test_the_proposed_username_is_plain_and_free(make_user):
    assert propose_username("Noël", "Müller-Rossi") == "noel.muller-rossi"
    assert propose_username("  Jean  Luc ", "D'Essai") == "jean-luc.d-essai"
    assert propose_username("", "Fontaine") == "fontaine"
    assert propose_username("Ж", "字") == ""
    make_user("noel.muller-rossi", "technicien")
    make_user("noel.muller-rossi2", "technicien")
    assert propose_username("Noël", "Müller-Rossi") == "noel.muller-rossi3"


def test_a_taken_name_gets_a_number_and_a_chosen_username_is_kept(client, make_user):
    make_user("elodie.de-la-fontaine", "technicien")
    _add(client)
    assert User.objects.filter(username="elodie.de-la-fontaine2").exists()
    _add(client, username=" Elodie.F ")
    assert User.objects.filter(username="elodie.f").exists()


def test_names_without_latin_letters_ask_for_the_username(client):
    count = User.objects.count()
    response = _add(client, first_name="Ж", last_name="字")
    assert response.status_code == 200
    page = response.content.decode().replace("&#x27;", "'")
    assert "Indiquez l'identifiant, par exemple prenom.nom." in page
    assert User.objects.count() == count


def test_an_error_keeps_what_was_written_and_asks_for_the_password_again(client):
    count = User.objects.count()
    response = _add(client, work_phone="appelez-moi", last_name="")
    assert response.status_code == 200
    page = response.content.decode().replace("&#x27;", "'")
    assert "corrigez les éléments signalés et retapez le mot de passe provisoire." in page
    assert "Indiquez le nom de famille." in page
    for kept in ("Élodie", "appelez-moi", "elodie@exemple.test", "2027-01-04"):
        assert f'value="{kept}"' in page, kept
    assert PROVISIONAL not in page
    assert User.objects.count() == count
    assert not AuditEntry.objects.filter(action="account.create").exists()


@pytest.mark.parametrize("role", ["bureau", "technicien"])
@pytest.mark.parametrize("method", ["get", "post"])
def test_only_the_direction_adds_an_employee(login_client, make_user, role, method):
    client = login_client(make_user(f"essai.{role}", role))
    count = User.objects.count()
    assert getattr(client, method)(reverse("staff:new"), PERSON).status_code == 403
    assert User.objects.count() == count


def test_the_page_starts_with_the_person(client):
    page = client.get(reverse("staff:new")).content.decode()
    order = [
        page.index(f'name="{name}"') for name in ("first_name", "last_name", "role", "username")
    ]
    assert order == sorted(order)
    assert page.index("La personne") < page.index("Sa connexion")
    # La proposition pendant la saisie suit la même règle que le serveur (propose_username.js).
    assert 'data-username-from="id_first_name id_last_name"' in page
    assert "accounts/propose_username" in page
    script = Path("apps/accounts/static/accounts/propose_username.js").read_text(encoding="utf-8")
    assert "[^a-z0-9]+" in script and 'normalize("NFD")' in script
