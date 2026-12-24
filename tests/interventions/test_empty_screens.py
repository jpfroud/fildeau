"""Écrans vides qui disent quoi faire (cahier de recette, partie 5.3 ; D-535).

Base vide : chaque liste dit d'où viendront ses lignes, le planning sans personne mène à
« Employés », « Tous les groupes » dit comment en créer un. « Suivi » et les Tableaux sont
traités ailleurs. Les guillemets de ces phrases sont insécables : un « ne reste jamais seul en fin
de ligne (captures de passe-bureau/024).
"""

import re
from html import unescape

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
        # L'onglet unique « À planifier » (décision 27) ; /a-planifier/ y renvoie.
        "interventions:list": "Chaque nouvelle intervention arrive ici",
    }
    for name, text in expected.items():
        assert text in _page(office, name), name


# Point 11 de f4 dans « décidé contre fait » : une liste vide est une carte (icône de la rubrique,
# phrase de D-535 raccourcie, bouton dans la carte) ; le style est celui de la branche du look.
# « Nouvelle intervention », jamais « Nouvelle demande ».
EMPTY_LISTS = [
    # « À planifier » : « Nouvelle intervention » est déjà dans sa barre ; la carte mène à
    # l'autre source, les bons reçus (liste t1 n° 18).
    (
        "interventions:list",
        "i-clipboard",
        "Aucune intervention à planifier",
        "intake:inbox",
        "Voir les bons reçus",
    ),
    (
        "worksites:list",
        "i-helmet",
        "Aucun chantier à afficher.",
        "worksites:create",
        "Nouveau chantier",
    ),
    (
        "subcontractors:list",
        "i-helmet",
        "Aucun sous-traitant à afficher.",
        "subcontractors:create",
        'Ajouter<span class="visually-hidden"> un sous-traitant</span>',
    ),
    (
        "documents:list",
        "i-folder",
        "Aucun document rangé pour l'instant.",
        "documents:add",
        "Ajouter un document",
    ),
]


@pytest.mark.parametrize(("name", "icon", "phrase", "action", "label"), EMPTY_LISTS)
def test_an_empty_list_is_a_card_with_its_icon_phrase_and_button(
    login_client, bureau, name, icon, phrase, action, label
):
    page = _page(login_client(bureau), name)
    card = re.search(r'<div class="card empty-state">(.*?)</div>', page, re.S)
    assert card, name
    body = card.group(1)
    assert body.lstrip().startswith(f'<span class="row-icon {icon}" aria-hidden="true"></span>')
    assert phrase in unescape(body)
    assert f'<a class="button secondary" href="{reverse(action)}">{label}</a>' in body
    assert "Nouvelle demande" not in page and "Créez l" not in page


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
    # La carte des listes vides (B-F13, lot L7) : « Nouveau groupe » en bouton dans la carte.
    assert f'<a class="button secondary" href="{reverse("chat:create")}">Nouveau groupe</a>' in page
