"""Formulaire refusé (liste C2) : tout ce qui manque est dit du premier coup (R25-13, R31-3) et la
phrase d'erreur d'un champ est reliée à lui pour un lecteur d'écran (R25-15)."""

import re

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db

# Un formulaire envoyé tout vide par le navigateur porte ses champs vides.
EMPTY = {"requester_name": "", "description": ""}


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _described(page: str, ident: str) -> bool:
    """Le champ ``ident`` est dit invalide et lu avec sa phrase ``{ident}_error``."""
    tag = re.search(rf'<(?:input|select)[^>]*id="{ident}"[^>]*>', page)
    return bool(
        tag
        and 'aria-invalid="true"' in tag.group(0)
        and re.search(rf'aria-describedby="[^"]*\b{ident}_error\b', tag.group(0))
        and f'<ul class="errorlist" id="{ident}_error">' in page
    )


def test_an_empty_request_says_the_requester_type_the_first_time(office):
    page = office.post(reverse("interventions:create"), EMPTY).content.decode()
    assert "Indiquez le demandeur." in page
    assert "Choisissez le type de demandeur." in page
    assert _described(page, "id_requester_name")
    assert _described(page, "id_requester_kind")


def test_an_empty_worksite_says_the_client_type_the_first_time(office):
    page = office.post(reverse("worksites:create"), EMPTY).content.decode()
    assert "Choisissez le type de client." in page


def test_a_typed_building_reads_its_refused_street_with_the_field(office):
    page = office.post(reverse("interventions:create"), {"number": "3"}).content.decode()
    assert "Indiquez la rue." in page
    assert _described(page, "id_street")


def test_pages_carry_the_refused_form_script(office):
    page = office.get(reverse("interventions:create")).content.decode()
    assert 'core/refused.js" defer>' in page
