"""« Annuler » à droite du bouton principal de chaque formulaire de page (C-F9, D-368) : il ramène
au même endroit que le retour de l'en-tête, sans rien enregistrer. Données fictives."""

import re

import pytest
from django.urls import reverse

from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _pages(bureau, technicien):
    logement = factories.location()
    site = make.worksite(bureau, team=[technicien])
    make.step(site, bureau, label="Colonnes", team=[technicien])
    return [
        # La correction d'un client ou d'une régie a sa page depuis le lot L5 (C-G7).
        reverse("directory:requester_update", args=[factories.requester().pk]),
        reverse("directory:person_update", args=[factories.person().pk]),  # C-G7, point 12
        reverse("directory:building_update", args=[logement.building.pk]),
        reverse("directory:location_update", args=[logement.pk]),
        reverse("directory:occupant", args=[logement.pk]),
        reverse("directory:company_update", args=[factories.company(bureau).pk]),
        reverse("worksites:photo_add", args=[site.number]),
        reverse("worksites:observation_add", args=[site.number]),
        reverse("worksites:extra_add", args=[site.number]),
        reverse("worksites:deposit_add", args=[site.number]),
        reverse("chat:create"),
    ]


def test_each_page_form_can_be_left_without_saving(office, bureau, technicien):
    for url in _pages(bureau, technicien):
        page = office.get(url).content.decode()
        back = re.search(r'<a class="back" href="([^"]+)">', page)
        actions = re.search(r'<div class="actions">(.*?)</div>', page, re.S)
        assert back and actions, url
        cancel = f'<a class="button secondary" href="{back.group(1)}">Annuler</a>'
        assert cancel in actions.group(1), url
        # Le bouton principal vient d'abord, « Annuler » à sa droite.
        assert actions.group(1).index('type="submit"') < actions.group(1).index(cancel), url
