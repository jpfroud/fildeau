"""Chaque oubli dit quoi faire (liste C2, P43-7) : jamais « Ce champ est obligatoire. », et un
écran refusé a l'encadré du haut."""

import pytest
from django.urls import reverse

from apps.accounts.forms import ProvisionalPasswordForm
from apps.interventions.forms_field import HoursForm, MaterialFields
from apps.staff.forms import ClosureForm, LeaveForForm, LeaveForm
from apps.subcontractors.forms import SubcontractorCreateForm
from apps.timesheets.forms import OvertimeForm

FIELDS = [
    (SubcontractorCreateForm, "prenom", "Indiquez le prénom."),
    (SubcontractorCreateForm, "nom", "Indiquez le nom de famille."),
    (SubcontractorCreateForm, "mot_de_passe1", "Indiquez le mot de passe provisoire."),
    (LeaveForm, "start_date", "Indiquez le premier jour."),
    (LeaveForForm, "employee", "Choisissez l'employé."),
    (ClosureForm, "start_date", "Indiquez le premier jour."),
    (ClosureForm, "label", "Indiquez le libellé."),
    (MaterialFields, "label", "Indiquez l'article."),
    (MaterialFields, "quantity", "Indiquez la quantité."),
    (HoursForm, "day", "Indiquez le jour."),
    (OvertimeForm, "duration", "Indiquez la durée."),
    (ProvisionalPasswordForm, "password1", "Indiquez le mot de passe provisoire."),
    (ProvisionalPasswordForm, "password2", "Retapez le mot de passe provisoire."),
]


@pytest.mark.parametrize(("form", "name", "text"), FIELDS)
def test_a_missing_field_says_what_to_do(form, name, text):
    assert form.base_fields[name].error_messages["required"] == text


def test_changing_the_password_says_what_is_missing(login_client, bureau):
    sent = {"old_password": ""}
    text = login_client(bureau).post(reverse("accounts:password_change"), sent).content.decode()
    assert "Le mot de passe n'est pas changé&nbsp;: corrigez les éléments signalés." in text
    assert "Indiquez votre mot de passe actuel." in text
    assert "Indiquez le nouveau mot de passe." in text
    assert "Ce champ est obligatoire." not in text


@pytest.mark.parametrize(
    ("url", "sent", "banner"),
    [
        ("fleet:vehicle_add", {"name": ""}, "Le véhicule n'est pas enregistré"),
        ("stock:families", {"name": ""}, "La famille n'est pas ajoutée"),
    ],
)
def test_a_refused_screen_has_the_box_at_the_top(login_client, bureau, url, sent, banner):
    text = login_client(bureau).post(reverse(url), sent).content.decode()
    assert f'<div class="errors" role="alert"><p>{banner}&nbsp;: corrigez' in text
