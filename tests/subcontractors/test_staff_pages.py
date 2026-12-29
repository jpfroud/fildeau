"""Comptes du personnel sans sous-traitant (spec 018, T012 ; FR-001, FR-005, R6 de la revue).

Un sous-traitant au nom piégé n'apparaît ni dans « Employés » (liste, présence, recherche
globale) ni dans « Congés » ; sa fiche d'employé, ses congés, ses absences, ses jours de
travail et sa fiche de compte répondent 404, sans rien changer ; aucune fiche d'employé n'est
créée pour lui ; les comptes de la Direction ne proposent jamais le rôle. Données fictives.
"""

import io
from unittest import mock

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse

from apps.accounts.forms import AccountCreateForm, AccountUpdateForm
from apps.accounts.models import User
from apps.core.models import AuditEntry
from apps.staff.models import Employee
from apps.staff.search import EmployeeSearch
from tests import factories

pytestmark = pytest.mark.django_db

TRAP = "Sentinelle"


@pytest.fixture
def trapped(firm):
    """Sous-traitant dont le nom ne se trouve nulle part ailleurs."""
    return factories.subcontractor(firm, first_name="Sam", last_name=TRAP)


def test_no_employee_record_is_created_for_a_subcontractor(trapped, technicien):
    assert not Employee.objects.filter(user=trapped).exists()
    assert Employee.objects.filter(user=technicien).exists()


@pytest.mark.parametrize("viewer", ["bureau", "direction"])
def test_the_employee_list_and_its_search_never_show_a_subcontractor(
    request, login_client, trapped, technicien, viewer
):
    client = login_client(request.getfixturevalue(viewer))
    page = client.get(reverse("staff:list"))
    assert page.status_code == 200
    assert technicien.last_name in page.content.decode()
    assert TRAP not in page.content.decode()
    searched = client.get(reverse("staff:list"), {"q": TRAP.lower()})
    assert searched.status_code == 200
    assert TRAP not in searched.content.decode()


@pytest.mark.parametrize("viewer", ["bureau", "direction"])
def test_the_employees_group_of_the_global_search_never_finds_a_subcontractor(
    request, login_client, trapped, viewer
):
    user = request.getfixturevalue(viewer)
    assert EmployeeSearch().search(user, TRAP.lower()) is None
    page = login_client(user).get(reverse("search"), {"q": TRAP.lower()})
    assert page.status_code == 200
    assert TRAP not in page.content.decode()


@pytest.mark.parametrize("viewer", ["bureau", "direction"])
def test_the_leave_overview_never_counts_a_subcontractor(
    request, login_client, trapped, technicien, viewer
):
    page = login_client(request.getfixturevalue(viewer)).get(reverse("staff:leave"))
    assert page.status_code == 200
    assert technicien.last_name in page.content.decode()
    assert TRAP not in page.content.decode()


# Pages d'un compte du personnel, par leur nom : (route, méthode).
DIRECTION_PAGES = [
    ("staff:detail", "get"),
    ("staff:edit", "get"),
    ("staff:edit", "post"),
    ("staff:departure", "get"),
    ("staff:departure", "post"),
    ("staff:reinstate", "get"),
    ("staff:reinstate", "post"),
    ("staff:photo", "get"),
    ("staff:photo_set", "post"),
    ("staff:photo_remove", "post"),
    ("staff:employee_leave", "get"),
    ("staff:entitlement", "post"),
    ("staff:leave_add", "get"),
    ("staff:leave_add", "post"),
    ("staff:employee_absences", "get"),
    ("staff:documents", "get"),
    ("staff:documents", "post"),
    ("staff:payslips", "get"),
    ("staff:payslips", "post"),
    ("staff:schedule", "get"),
    ("staff:schedule", "post"),
    ("accounts:detail", "get"),
    ("accounts:detail", "post"),
    ("accounts:deactivate", "post"),
    ("accounts:reactivate", "post"),
    ("accounts:password_reset", "get"),
    ("accounts:password_reset", "post"),
    ("accounts:close_sessions", "post"),
    ("accounts:two_factor_reset", "post"),
    ("accounts:unlock", "post"),
]
OFFICE_PAGES = [
    ("staff:detail", "get"),
    ("staff:photo", "get"),
    ("staff:employee_leave", "get"),
    ("staff:employee_absences", "get"),
    ("staff:payslips", "get"),
    ("staff:payslips", "post"),
]


@pytest.mark.parametrize(("route", "method"), DIRECTION_PAGES)
def test_every_staff_and_account_page_of_a_subcontractor_is_404_for_the_direction(
    login_client, direction, trapped, route, method
):
    client = login_client(direction)
    before = User.objects.filter(pk=trapped.pk).values().get()
    entries = AuditEntry.objects.count()
    response = getattr(client, method)(reverse(route, args=[trapped.pk]))
    assert response.status_code == 404
    assert TRAP not in response.content.decode()
    assert User.objects.filter(pk=trapped.pk).values().get() == before
    assert AuditEntry.objects.count() == entries
    assert not Employee.objects.filter(user=trapped).exists()


@pytest.mark.parametrize(("route", "method"), OFFICE_PAGES)
def test_the_office_pages_of_a_subcontractor_are_404_for_the_office(
    login_client, bureau, trapped, route, method
):
    response = getattr(login_client(bureau), method)(reverse(route, args=[trapped.pk]))
    assert response.status_code == 404


def test_the_same_pages_still_open_for_an_employee(login_client, direction, technicien):
    client = login_client(direction)
    for route in ("staff:detail", "staff:employee_leave", "accounts:detail"):
        assert client.get(reverse(route, args=[technicien.pk])).status_code == 200


# --- Comptes de la Direction et commande : jamais le rôle « Sous-traitant » (FR-005) ----


def test_the_account_forms_never_offer_the_subcontractor_role(technicien):
    offered = {
        "création": dict(AccountCreateForm().fields["role"].choices),
        "modification": dict(AccountUpdateForm(instance=technicien).fields["role"].choices),
    }
    for choices in offered.values():
        assert set(choices) == {"direction", "bureau", "technicien"}
        assert "sous_traitant" not in choices


def test_a_forged_creation_with_the_subcontractor_role_is_refused(login_client, direction):
    response = login_client(direction).post(
        reverse("staff:new"),
        {
            "username": "faux.sous.traitant",
            "first_name": "Sam",
            "last_name": "Exemple",
            "role": "sous_traitant",
            "password1": "Provisoire-Fictif-2027!",
            "password2": "Provisoire-Fictif-2027!",
        },
    )
    assert response.status_code == 200
    assert response.context["form"].has_error("role")
    assert not User.objects.filter(username="faux.sous.traitant").exists()


def test_a_forged_role_change_to_subcontractor_is_refused(login_client, direction, technicien):
    response = login_client(direction).post(
        reverse("accounts:detail", args=[technicien.pk]),
        {
            "first_name": "Tom",
            "last_name": "Terrain",
            "role": "sous_traitant",
            "is_field_worker": "",
        },
    )
    assert response.status_code == 200
    assert response.context["form"].has_error("role")
    technicien.refresh_from_db()
    assert technicien.role == "technicien"


def test_the_account_command_refuses_the_subcontractor_role():
    with (
        mock.patch("getpass.getpass", side_effect=["Fort-Fictif-2027!"] * 2),
        pytest.raises(CommandError, match="sous_traitant"),
    ):
        call_command(
            "create_account",
            "--username",
            "commande.sous.traitant",
            "--role",
            "sous_traitant",
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
    assert not User.objects.filter(username="commande.sous.traitant").exists()
