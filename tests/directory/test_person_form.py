"""D-071 dans les deux sens (revue GStack du lot f4) : « Modifier » une personne envoie à l'adresse
de sa fiche, qu'une version d'avant accepte aussi ; jamais à « …/modifier/ », qu'elle ne connaît
pas (retour arrière pendant que la page est ouverte)."""

import pytest
from django.urls import reverse

from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def test_the_person_form_posts_to_the_sheet_address(office):
    person = factories.person(name="Paul Fictif")
    page = office.get(reverse("directory:person_update", args=[person.pk])).content.decode()
    sheet = reverse("directory:person", args=[person.pk])
    assert f'<form method="post" action="{sheet}"' in page
