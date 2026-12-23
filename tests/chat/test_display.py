"""Noms, phrases et formulaires des groupes relus sur le vrai Safari d'iPhone et d'iPad
(relecture du 22.12.2026 : R-5, R-6, R-66, R-67, R-120). Données fictives."""

import pytest
from django.urls import reverse

from apps.chat import services as chat
from apps.chat.forms import NAME_REQUIRED
from apps.chat.models import Group
from apps.chat.templatetags.chat import group_initials, group_number, group_title, split_name
from tests import factories, pages

pytestmark = pytest.mark.django_db

SITE = "CH-2026-003 · Résidence des Tilleuls"


@pytest.mark.parametrize(
    ("name", "title", "number", "initials"),
    [
        (SITE, "Résidence des Tilleuls", "CH-2026-003", "RD"),
        ("CH-2026-012 · Villa (2)", "Villa (2)", "CH-2026-012", "VI"),
        ("Chantier Rive", "Chantier Rive", "", "CR"),
        ("CH-2026-003", "CH-2026-003", "", "CH"),
        ("Secrétariat · CH-2026-003", "Secrétariat · CH-2026-003", "", "SC"),
    ],
)
def test_a_worksite_group_shows_its_name_first_and_its_number_apart(name, title, number, initials):
    assert split_name(name) == (title, number)
    assert (group_title(name), group_number(name), group_initials(name)) == (
        title,
        number,
        initials,
    )


def test_the_list_and_the_conversation_put_the_name_before_the_number(client, bureau):
    group = factories.chat_group(bureau, name=SITE)
    client.force_login(bureau)
    page = client.get(reverse("chat:groups")).content.decode()
    assert '<span class="chat-row-name">Résidence des Tilleuls' in page
    assert '<span class="chat-row-number">CH-2026-003</span>' in page
    assert '<span class="chat-avatar" aria-hidden="true">RD</span>' in page
    page = client.get(reverse("chat:conversation", args=[group.pk])).content.decode()
    assert '<h1 class="chat-title">Résidence des Tilleuls</h1>' in page
    assert '<span class="chat-number">CH-2026-003</span>' in page


def test_all_groups_keep_the_number_under_the_name(client, direction, bureau):
    """Revue GStack de R-6 : dans « Tous les groupes », deux chantiers du même nom restent
    distincts par leur numéro, sous le nom comme dans « Mes groupes »."""
    factories.chat_group(bureau, name=SITE)
    client.force_login(direction)
    page = client.get(reverse("chat:all")).content.decode()
    assert '<span class="chat-row-name">Résidence des Tilleuls' in page
    assert '<span class="chat-row-number">CH-2026-003</span>' in page


def test_an_empty_list_never_says_there_is_no_group_at_all(client, direction, bureau):
    """R-5 : la Direction qui n'est dans aucun groupe est renvoyée à « Tous les groupes »."""
    factories.chat_group(bureau, name="Secrétariat")
    client.force_login(direction)
    page = client.get(reverse("chat:groups")).content.decode()
    assert "Vous n'êtes dans aucun groupe pour l'instant." in page
    assert '<div class="card empty-state">' in page
    assert (
        f'<a class="button secondary" href="{reverse("chat:all")}">Voir tous les groupes</a>'
    ) in page
    assert "Aucun groupe pour l" not in page


@pytest.mark.parametrize(
    ("role", "said", "step"),
    [
        ("bureau", "Vous n'êtes dans aucun groupe pour l'instant.", "chat:create"),
        ("technicien", "Vous ne faites partie d'aucun groupe pour l'instant.", None),
    ],
)
def test_my_empty_list_is_a_card_too(request, client, role, said, step):
    """D-606 : « Mes groupes » vide, la même carte que les autres listes vides ; l'action suivante
    pour qui peut créer un groupe, aucune pour un ouvrier."""
    client.force_login(request.getfixturevalue(role))
    page = client.get(reverse("chat:groups")).content.decode()
    start = '<div class="card empty-state"><span class="row-icon i-chat" aria-hidden="true"></span>'
    assert page.count(start) == 1
    card = page.split(start)[1].split("</div>")[0]
    assert card.startswith(f"<p>{said}")
    assert ("<a " in card) is (step is not None)
    assert step is None or f'href="{reverse(step)}"' in card


def test_no_group_at_all_is_a_card_with_the_next_step(client, direction):
    """B-F13 (point 11 de la liste L7) : « Tous les groupes » vide, une carte avec l'icône de la
    rubrique, la phrase et « Nouveau groupe », comme les autres listes vides."""
    client.force_login(direction)
    page = client.get(reverse("chat:all")).content.decode()
    assert (
        '<div class="card empty-state"><span class="row-icon i-chat" aria-hidden="true"></span>'
        "<p>Aucun groupe pour l'instant.</p>"
        f'<a class="button secondary" href="{reverse("chat:create")}">Nouveau groupe</a></div>'
    ) in page


def test_the_office_without_the_direction_gets_no_link_to_all_groups(client, bureau):
    client.force_login(bureau)
    page = client.get(reverse("chat:groups")).content.decode()
    assert "Vous n'êtes dans aucun groupe" in page
    assert reverse("chat:all") not in page


def test_a_new_group_without_name_shows_the_common_banner(client, bureau):
    """R-120 : le bandeau commun, et quoi faire, comme les autres formulaires."""
    client.force_login(bureau)
    response = client.post(reverse("chat:create"), {"name": "  "})
    page = response.content.decode()
    assert response.status_code == 200
    assert """<div class="errors" role="alert"><p>Le groupe n'est pas créé""" in page
    assert NAME_REQUIRED in page and "Ce champ est obligatoire." not in page
    assert not Group.objects.exists()


def test_a_subcontractor_member_says_why_he_has_no_remove_button(client, bureau):
    """R-67 : il entre et sort tout seul ; un seul titre au-dessus des personnes à ajouter. La
    raison vient de l'app qui tient le groupe (apps/chat/links.py) : aucune ici."""
    firm = factories.company(bureau)
    worker = factories.subcontractor(firm, first_name="Noa", last_name="Essai")
    group = chat.linked_create(actor=bureau, name=SITE, members=[worker])
    client.force_login(bureau)
    page = pages.as_read(client.get(reverse("chat:members", args=[group.pk])).content.decode())
    assert "il entre et sort tout seul · ajouté par" in page
    assert 'class="card chat-manage chat-add"' in page
