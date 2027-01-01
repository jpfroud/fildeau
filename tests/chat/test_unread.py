"""Non-lus (FR-002b, FR-006, FR-018, D-237, SC-005) : messages des autres, ni lignes
d'information ni messages retirés ; pastille rouge au menu et sur la tuile de l'« Accès rapide »
pour les groupes actifs, sur chaque groupe de la liste ; « 99+ » au-delà de 99."""

import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.chat import services, unread
from apps.chat.models import Message
from apps.notifications.services import shell_counts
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


NEW = '<li class="chat-new" data-new><span>Nouveaux messages</span></li>'


def _open(client, group, **params) -> str:
    return client.get(reverse("chat:conversation", args=[group.pk]), params).content.decode()


def test_the_new_messages_start_under_a_line(login_client, bureau, technicien, group):
    """R40-2 (D-706) : avec dix non-lus, rien ne disait où ils commençaient. La ligne est devant le
    premier message non lu d'une autre personne, son séparateur de jour compris ; ni une ligne
    d'information, ni un message à soi, ni un message retiré n'en sont. Tout est lu ensuite : la
    ligne n'est plus là à la visite suivante, ni sur une page de messages précédents."""
    client = login_client(technicien)
    read = factories.chat_message(group, bureau, text="Déjà lu")
    _open(client, group)
    page = _open(client, group)
    assert "data-new" not in page and "data-read" not in page
    services.rename(group, actor=bureau, name="Nouveau nom")
    factories.chat_message(group, technicien, text="Le mien")
    gone = factories.chat_message(group, bureau, text="Retiré")
    services.retract(group, gone.pk, actor=bureau)
    first = factories.chat_message(group, bureau, text="Le premier non lu")
    factories.chat_message(group, bureau, text="Le suivant")
    page = _open(client, group)
    assert page.count(NEW) == 1
    assert page.index(f'id="m{gone.pk}"') < page.index(NEW) < page.index(f'id="m{first.pk}"')
    assert f'data-read="{read.pk}"' in page  # d'où le script la replace, « précédents » chargés
    assert "data-new" not in _open(client, group)
    assert "data-new" not in _open(client, group, avant=first.pk)


def test_the_line_comes_before_the_day_it_opens(login_client, bureau, technicien, group):
    """Reçus depuis hier soir : « Nouveaux messages », puis « Aujourd'hui », puis le message."""
    old = factories.chat_message(group, bureau, text="Hier")
    Message.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=1))
    group.memberships.filter(user=technicien).update(last_read_id=old.pk)
    factories.chat_message(group, bureau, text="Ce matin")
    page = _open(login_client(technicien), group)
    today = page.index('<li class="chat-day"', page.index(f'id="m{old.pk}"'))
    assert page.index(f'id="m{old.pk}"') < page.index(NEW) < today


def test_more_unread_than_a_page_start_at_its_top(login_client, bureau, technicien, group):
    """Plus de 50 non-lus : la ligne est en haut de la page ; « Messages précédents » la remonte."""
    messages = [factories.chat_message(group, bureau, text=f"Message {i}") for i in range(60)]
    page = _open(login_client(technicien), group)
    assert page.count(NEW) == 1
    assert page.index(NEW) < page.index(f'id="m{messages[10].pk}"')
    assert f'id="m{messages[9].pk}"' not in page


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


def test_the_menu_adds_up_every_active_group(direction, bureau, technicien, technicien_b):
    """La pastille additionne ses groupes (D-905) : les mêmes messages que la liste, sans les
    siens, les retirés, les déjà lus, ni ceux d'un groupe archivé ou d'un groupe des autres."""
    groups = [
        factories.chat_group(bureau, technicien, technicien_b, name=f"Groupe {rank}")
        for rank in range(3)
    ]
    foreign = factories.chat_group(bureau, technicien_b, name="Sans lui")
    for group in (*groups, foreign):
        for author in (bureau, bureau, technicien_b):
            factories.chat_message(group, author)
    factories.chat_message(groups[0], technicien)
    gone = factories.chat_message(groups[0], bureau)
    services.retract(groups[0], gone.pk, actor=bureau)
    first = groups[1].messages.order_by("pk").first()
    groups[1].memberships.filter(user=technicien).update(last_read_id=first.pk)
    services.archive(groups[2], actor=direction)
    listed = unread.per_group(technicien, [groups[0].pk, groups[1].pk])
    assert listed == {groups[0].pk: 3, groups[1].pk: 2}
    assert unread.total(technicien) == shell_counts(technicien)[1] == 5
    assert shell_counts(direction)[1] == 0
