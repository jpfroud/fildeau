"""« Nouveau chantier » accepte des valeurs de départ dans son adresse (spec 022, R1, R10 ; RV7).

``?nom=&devis=&montant=&client=`` : chaque valeur passe par le champ du formulaire ; une valeur
invalide est ignorée ; rien n'est enregistré avant « Créer le chantier » ; sans paramètre, la page
reste celle d'aujourd'hui."""

import re
from html import unescape
from urllib.parse import urlencode

import pytest
from django.urls import reverse

from apps.worksites.models import Worksite
from tests import factories

pytestmark = pytest.mark.django_db
CREATE = reverse("worksites:create")
# Les deux jetons de la page changent à chaque ouverture : sécurité, et envoi (D-906).
TOKENS = re.compile(r'name="(?:csrfmiddlewaretoken|token)" value="[^"]+"')


def page(browser, **params) -> str:
    url = f"{CREATE}?{urlencode(params)}" if params else CREATE
    response = browser.get(url)
    assert response.status_code == 200
    return TOKENS.sub("", unescape(response.content.decode()))


def test_valid_start_values_fill_the_form_and_save_nothing(login_client, bureau):
    client = factories.requester(name="Exemple Gérance SA")
    office = login_client(bureau)
    found = page(
        office,
        nom="  Rénovation   de la buanderie ",
        devis="AN-00123",
        montant="48763.20",
        client=client.pk,
    )
    assert 'value="Rénovation de la buanderie"' in found
    # Le montant se lit dans son champ comme un montant enregistré (D-391).
    assert 'value="AN-00123"' in found and 'value="48\'763.20"' in found
    assert f'value="{client.pk}"' in found and "Exemple Gérance SA" in found
    assert not Worksite.objects.exists()


def test_invalid_start_values_are_ignored(login_client, bureau):
    office = login_client(bureau)
    plain = page(office)
    found = page(office, nom="x" * 500, devis="D" * 80, montant="douze", client=999999)
    assert found == plain
    assert page(office, montant="-5") == plain and page(office, client="abc") == plain


def test_without_parameters_the_page_is_unchanged(login_client, bureau):
    office = login_client(bureau)
    assert page(office) == page(office, autre="valeur")


def test_the_field_never_gets_start_values(login_client, technicien):
    response = login_client(technicien).get(f"{CREATE}?{urlencode({'nom': 'Essai'})}")
    assert response.status_code in (302, 403, 404)
