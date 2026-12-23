"""Un téléphone de neuf chiffres sans 0 devant reçoit son 0 (constat R56-10, D-732).

Excel retire le 0 d'un numéro qu'il prend pour un nombre ; en Suisse et en France, un numéro sans
indicatif du pays en a dix, le premier est un 0. Une seule règle (``normalize.phone``), la même à
l'import et dans chaque champ de téléphone de l'application.
"""

import importlib
import pkgutil

import pytest
from django import forms
from django.urls import reverse

import apps
from apps.directory import normalize
from apps.directory.forms import BuildingForm, PhoneField
from tests import factories


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("220000099", "0220000099"),
        ("78 000 00 11", "078 000 00 11"),
        ("78.000.00.11", "078.000.00.11"),
        ("78/000 00 11", "078/000 00 11"),
        ("78\u00a0000\u202f00\u00a011", "078\u00a0000\u202f00\u00a011"),  # espaces d'Excel
        ("(78) 000 00 11", "(078) 000 00 11"),
        ("6 00 00 00 11", "06 00 00 00 11"),  # un portable français
    ],
)
def test_nine_digits_get_their_zero(typed, kept):
    assert normalize.phone(typed) == kept
    assert normalize.phone(kept) == kept  # une seconde fois ne change plus rien


@pytest.mark.parametrize(
    "typed",
    [
        "",
        "022 000 00 99",
        "022 000 00 9",  # neuf chiffres, mais déjà un 0 : il en manque un ailleurs
        "+41 22 000 00 99",
        "+412200000",  # neuf chiffres après un « + »
        "0041 22 000 00 99",
        "00 41 2200 000",
        "2200000",
        "22 000 00 999",
        "78 000 00 11 (bureau)",
        "78 000 00 11 / 78 000 00 12",
        "int. 220000099",
        "²²000009911",
    ],
)
def test_any_other_number_stays_as_written(typed):
    assert normalize.phone(typed) == typed


def _forms() -> list[type[forms.BaseForm]]:
    """Tous les formulaires de l'application : une classe non importée ne serait pas vue."""
    for module in pkgutil.walk_packages(apps.__path__, "apps."):
        if ".migrations" not in module.name and "forms" in module.name.rsplit(".", 1)[-1]:
            importlib.import_module(module.name)

    def below(parent):
        for child in parent.__subclasses__():
            yield child
            yield from below(child)

    return [form for form in below(forms.BaseForm) if form.__module__.startswith("apps.")]


@pytest.mark.parametrize(
    ("first", "second", "same"),
    [
        ("079 000 60 01", "0790006001", True),
        ("079 000 60 01", "+41 79 000 60 01", True),
        ("0041 79 000 60 01", "+41790006001", True),
        ("04 50 00 60 01", "+33 4 50 00 60 01", True),
        ("079 000 60 01", "079 000 60 02", False),
        ("079 000 60 01", "", False),
        ("117", "0117", False),
        ("", "", True),
    ],
)
def test_the_same_number_whatever_the_way_it_is_written(first, second, same):
    """« C'est le demandeur » (D-735) : un numéro écrit autrement n'est pas un nouveau numéro."""
    assert normalize.same_number(first, second) is same
    assert normalize.same_number(second, first) is same


def test_every_phone_field_of_the_application_follows_the_rule():
    """Un nouveau champ de téléphone écrit autrement ferait échouer cet essai."""
    found = {
        (form.__name__, name): field
        for form in _forms()
        for name, field in getattr(form, "base_fields", {}).items()
        if "phone" in name
    }
    assert len(found) >= 12
    assert {key for key, field in found.items() if not isinstance(field, PhoneField)} == set()
    # P43-9 : et ouvre le clavier du téléphone.
    wrong = {key for key, field in found.items() if field.widget.input_type != "tel"}
    assert wrong == set()


def test_a_postal_code_opens_the_digits():
    """P43-9 : « NPA » de « Modifier l'immeuble », comme dans « Nouvelle intervention »."""
    assert 'inputmode="numeric"' in str(BuildingForm()["postal_code"])


def test_a_completed_number_must_fit_like_any_other():
    """Le 0 ajouté compte dans la longueur : un message, jamais une erreur de la base."""
    assert PhoneField(max_length=10).clean("780000011") == "0780000011"
    with pytest.raises(forms.ValidationError):
        PhoneField(max_length=9).clean("780000011")


@pytest.mark.django_db
def test_a_sheet_typed_by_hand_keeps_the_completed_number(login_client, bureau):
    client = factories.requester(name="Mme Exemple", kind="particulier")
    person = factories.person(name="M. Modèle")
    office = login_client(bureau)
    for sheet, page, sent, kept in (
        (client, "requester", {"kind": "particulier", "phone": "78 000 00 11"}, "078 000 00 11"),
        (person, "person", {"phone": "220000099"}, "0220000099"),
        (person, "person", {"phone": "+41 22 000 00 99"}, "+41 22 000 00 99"),
    ):
        url = reverse(f"directory:{page}_update", args=[sheet.pk])
        assert office.post(url, {"name": sheet.name} | sent).status_code == 302
        sheet.refresh_from_db()
        assert sheet.phone == kept
