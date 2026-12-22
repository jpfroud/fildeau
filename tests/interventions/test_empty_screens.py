"""Écrans vides qui disent quoi faire (cahier de recette, partie 5.3 ; D-535).

Base vide : chaque liste dit d'où viendront ses lignes, le planning sans personne mène à
« Employés », « Tous les groupes » dit comment en créer un. « Suivi » et les Tableaux sont
traités ailleurs. Les guillemets de ces phrases sont insécables : un « ne reste jamais seul en fin
de ligne (captures de passe-bureau/024).
"""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def _page(client, name, **params) -> str:
    return client.get(reverse(name), params).content.decode()


def test_the_office_lists_say_where_their_lines_come_from(login_client, bureau):
    office = login_client(bureau)
    expected = {
        "billing:to_invoice": "Une intervention arrive ici quand le technicien la termine",
        "billing:to_reschedule": "quand le technicien la laisse «&nbsp;À poursuivre&nbsp;»",
        "planning:to_plan": "Chaque nouvelle demande arrive ici",
        "interventions:list": "Créez la première avec «&nbsp;Nouvelle demande&nbsp;»",
        "worksites:list": "Créez le premier avec «&nbsp;Nouveau chantier&nbsp;»",
    }
    for name, text in expected.items():
        assert text in _page(office, name), name


@pytest.mark.parametrize("name", ["planning:week", "planning:day"])
def test_the_week_without_anybody_leads_to_the_employees(login_client, bureau, name):
    page = _page(login_client(bureau), name)
    assert "Aucun intervenant pour le moment" in page
    assert "qu'il «&nbsp;intervient sur le terrain&nbsp;», dans" in page
    assert f'<a href="{reverse("staff:list")}">Employés</a>' in page


def test_the_dashboard_boxes_say_what_will_fill_them(login_client, direction):
    page = _page(login_client(direction), "home")
    assert "Un chantier figure ici dès que sa première étape commence" in page
    assert f'<a href="{reverse("worksites:create")}">créer un chantier</a>' in page
    assert "Les étapes des chantiers ouverts s&#x27;afficheront ici" not in page
    assert "Les étapes des chantiers ouverts s'afficheront ici" in page


def test_all_groups_says_how_to_create_one(login_client, direction):
    page = _page(login_client(direction), "chat:all")
    assert f'<a href="{reverse("chat:create")}">Nouveau groupe</a>' in page
