"""Non-lus (FR-002b, FR-006, FR-018, D-237, SC-005) : messages des autres, ni lignes
d'information ni messages retirés ; pastille rouge au menu et sur la tuile de l'« Accès rapide »
pour les groupes actifs, sur chaque groupe de la liste ; « 99+ » au-delà de 99."""

import re

import pytest
from django.urls import reverse

from apps.chat import services, unread
from tests import factories

pytestmark = pytest.mark.django_db


def test_unread_are_the_others_messages_only(bureau, technicien, group):
    factories.chat_message(group, technicien, text="Le mien")
    factories.chat_message(group, bureau, text="Le sien")
    gone = factories.chat_message(group, bureau, text="Retiré")
    services.retract(group, gone.pk, actor=bureau)
    services.rename(group, actor=bureau, name="Nouveau nom")  # ligne d'information
    assert unread.total(technicien) == 1
    assert unread.per_group(technicien, [group.pk]) == {group.pk: 1}
    assert unread.total(bureau) == 1  # le message du technicien


def test_a_new_member_has_no_unread_from_before(bureau, outsider, group):
    factories.chat_message(group, bureau, text="Avant son arrivée")
    services.add_members(group, actor=bureau, users=[outsider])
    assert unread.total(outsider) == 0
    factories.chat_message(group, bureau, text="Après")
    assert unread.total(outsider) == 1


def test_archived_groups_leave_the_menu_but_keep_their_count(direction, bureau, technicien, group):
    factories.chat_message(group, bureau, text="Avant l'archivage")
    services.archive(group, actor=direction)
    assert unread.total(technicien) == 0
    assert unread.per_group(technicien, [group.pk]) == {group.pk: 1}


@pytest.mark.parametrize(
    ("count", "shown", "unit", "present"),
    [
        (0, "0", "non lus", False),
        (1, "1", "non lu", True),
        (99, "99", "non lus", True),
        (100, "99+", "non lus", True),
    ],
)
def test_the_badge(count, shown, unit, present):
    badge = unread.Badge(count)
    assert (badge.shown, badge.unit, bool(badge)) == (shown, unit, present)


LINKS = re.compile(r'<a [^>]*href="/discussions/"[^>]*>(.*?)</a>', re.S)
BADGE = '<span class="visually-hidden">(</span>3<span class="visually-hidden"> non lus)</span>'


def _links(client) -> list[str]:
    """Le contenu des liens vers la liste des groupes : le menu, puis la tuile au téléphone."""
    return LINKS.findall(client.get(reverse("home")).content.decode())


def test_the_menu_and_the_quick_tile_show_the_count(login_client, bureau, technicien, group):
    for index in range(3):
        factories.chat_message(group, bureau, text=f"Message {index}")
    menu, tile = _links(login_client(technicien))
    assert f'<span class="nav-badge">{BADGE}</span>' in menu
    assert f'<span class="quick-badge">{BADGE}</span>' in tile
    factories.chat_message(group, technicien, text="Message du technicien")
    one = '<span class="visually-hidden">(</span>1<span class="visually-hidden"> non lu)'
    assert all(one in link for link in _links(login_client(bureau)))


def test_no_badge_for_ones_own_messages(login_client, technicien, group):
    factories.chat_message(group, technicien, text="Mon message")
    links = _links(login_client(technicien))
    assert len(links) == 2
    assert not any("badge" in link for link in links)


def test_each_group_of_the_list_shows_its_count_and_last_message(
    login_client, bureau, technicien, direction, group
):
    quiet = factories.chat_group(bureau, technicien, name="Calme")
    factories.chat_message(quiet, technicien, text="Mon dernier message")
    factories.chat_message(group, bureau, text="Deux mots")
    archived = factories.chat_group(bureau, technicien, name="Ancien")
    services.archive(archived, actor=direction)
    page = login_client(technicien).get(reverse("chat:groups")).content.decode()
    assert page.index("Secrétariat") < page.index("Calme")
    assert "Basile B. : Deux mots" in page
    assert "Vous : Mon dernier message" in page
    assert page.count("chat-badge") == 1
    assert "Groupes archivés (1)" in page
    assert page.index("Groupes archivés") < page.index("Ancien")
