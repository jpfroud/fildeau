"""Deux créations du même identifiant au même moment, et le véhicule d'un sous-traitant (D-892)."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import USERNAME_TAKEN, User
from apps.fleet.models import Vehicle
from apps.staff.forms import NewEmployeeForm
from apps.subcontractors.forms import SubcontractorCreateForm
from tests import factories

pytestmark = pytest.mark.django_db
SECRET = "Robinet-Fuite-2026!"


def test_a_subcontractor_created_twice_is_said(login_client, bureau, technicien, monkeypatch):
    """Le contrôle du formulaire a lu la base avant que l'autre envoi s'enregistre."""
    monkeypatch.setattr(
        SubcontractorCreateForm, "clean_identifiant", lambda form: form.cleaned_data["identifiant"]
    )
    firm = factories.company(bureau)
    page = login_client(bureau).post(
        reverse("subcontractors:create"),
        {
            "prenom": "Sam",
            "nom": "Essai",
            "identifiant": technicien.username,
            "entreprise_choix": "repertoire",
            "entreprise": firm.pk,
            "fin_acces": (timezone.localdate() + timedelta(days=30)).isoformat(),
            "mot_de_passe1": SECRET,
            "mot_de_passe2": SECRET,
        },
    )
    assert page.status_code == 200
    assert page.context["form"].errors == {"identifiant": [USERNAME_TAKEN]}


def test_an_employee_created_twice_is_said(login_client, direction, technicien, monkeypatch):
    monkeypatch.setattr(
        NewEmployeeForm, "clean_username", lambda form: form.cleaned_data["username"]
    )
    monkeypatch.setattr(NewEmployeeForm, "validate_unique", lambda form: None)
    boss = login_client(direction)
    form = boss.get(reverse("staff:new")).context["form"]
    data = {name: form[name].value() for name in form.fields if form[name].value() is not None}
    page = boss.post(
        reverse("staff:new"),
        data
        | {
            "username": technicien.username,
            "first_name": "Sam",
            "last_name": "Essai",
            "role": "technicien",
            "password1": SECRET,
            "password2": SECRET,
        },
    )
    assert page.status_code == 200
    assert page.context["form"].errors == {"username": [USERNAME_TAKEN]}
    assert not User.objects.filter(last_name="Essai").exists()


def test_the_vehicle_of_a_subcontractor_is_said_before_ending_access(login_client, bureau):
    person = factories.subcontractor(factories.company(bureau))
    office, url = login_client(bureau), reverse("subcontractors:detail", args=[person.pk])
    assert "à son nom" not in office.get(url).content.decode()
    Vehicle.objects.create(name="Fourgon", plate="GE 1", driver=person)
    page = office.get(url).content.decode()
    assert "Véhicule à son nom" in page and "Un véhicule reste à son nom" in page
