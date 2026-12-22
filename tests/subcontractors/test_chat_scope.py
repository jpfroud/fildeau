"""Groupes vus par le sous-traitant (spec 018, T042 ; US6 scénario 5, FR-018, FR-020).

Ses groupes de discussion sont ceux de ses chantiers : tout autre groupe, ses messages et ses
fichiers lui sont refusés (403) ; la page des membres se lit sans rien changer ; il ne retire
que ses propres messages ; « Tous les groupes », la création, « M'ajouter », l'archivage et la
réactivation lui sont refusés. Données fictives.
"""

import pytest
from django.urls import reverse

from apps.chat import services as chat
from apps.chat.models import Group, Membership, Message
from apps.chat.templatetags.chat import split_name
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def his_group(bureau, technicien, subcontractor):
    return chat.linked_create(
        actor=bureau, name="CH-2099-020 · Villa Une", members=[technicien, subcontractor]
    )


@pytest.fixture
def other_group(bureau, technicien):
    group = factories.chat_group(bureau, technicien, name="Secrétariat des essais")
    message = factories.chat_message(group, technicien, text="Message d'un autre groupe")
    factories.chat_file(message, name="autre-plan.pdf")
    return group


def test_his_list_shows_only_the_groups_of_his_worksites(
    subcontractor_client, his_group, other_group
):
    page = subcontractor_client.get(reverse("chat:groups")).content.decode()
    # R-6 : le nom du chantier d'abord, son numéro à part ; chacun cherché seul.
    his_title, his_number = split_name(his_group.name)
    assert his_number and his_title in page and his_number in page
    other_title, other_number = split_name(other_group.name)
    assert other_title not in page
    assert not other_number or other_number not in page


def test_another_group_its_messages_and_files_are_refused(
    subcontractor_client, technicien, his_group, other_group
):
    message = Message.objects.filter(group=other_group, kind="message").get()
    item = message.files.get()
    reads = [
        ("chat:conversation", [other_group.pk], {}),
        ("chat:poll", [other_group.pk], {"apres": 0}),
        ("chat:older", [other_group.pk], {"avant": message.pk + 1}),
        ("chat:members", [other_group.pk], {}),
        ("chat:file", [item.pk], {}),
        ("chat:thumb", [item.pk], {}),
        ("chat:photo_open", [item.pk], {}),
        ("chat:conversation", [other_group.pk + 1000], {}),
    ]
    for name, args, params in reads:
        response = subcontractor_client.get(reverse(name, args=args), params)
        assert response.status_code == 403, name
    writes = [
        ("chat:send", [other_group.pk], {"text": "Essai", "token": "a" * 32}),
        ("chat:away", [other_group.pk], {}),
        ("chat:mute", [other_group.pk], {"muted": "1"}),
        ("chat:members", [other_group.pk], {"action": "remove", "user": technicien.pk}),
        ("chat:retract", [other_group.pk, message.pk], {}),
        ("chat:thumbs_up", [other_group.pk, message.pk], {"pouce": "1"}),
        # Un message d'un autre groupe sous l'adresse de son groupe : refusé de même.
        ("chat:retract", [his_group.pk, message.pk], {}),
        ("chat:thumbs_up", [his_group.pk, message.pk], {"pouce": "1"}),
    ]
    for name, args, data in writes:
        response = subcontractor_client.post(reverse(name, args=args), data)
        assert response.status_code == 403, name
    message.refresh_from_db()
    assert not message.is_retracted
    assert Message.objects.filter(group=other_group, kind="message").count() == 1
    assert Membership.objects.filter(group=other_group, user=technicien).exists()


def test_the_members_page_is_read_only(subcontractor_client, technicien, his_group):
    url = reverse("chat:members", args=[his_group.pk])
    page = subcontractor_client.get(url).content.decode()
    assert technicien.display_name in page
    for absent in ("Ajouter des membres", "Renommer le groupe", 'name="action"'):
        assert absent not in page
    for data in (
        {"action": "add", "members": [technicien.pk]},
        {"action": "remove", "user": technicien.pk},
        {"action": "rename", "name": "Nouveau nom d'essai"},
    ):
        assert subcontractor_client.post(url, data).status_code == 403
    his_group.refresh_from_db()
    assert his_group.name == "CH-2099-020 · Villa Une"
    assert Membership.objects.filter(group=his_group, user=technicien).exists()


def test_he_retracts_only_his_own_message(
    subcontractor_client, technicien, subcontractor, his_group
):
    his = factories.chat_message(his_group, subcontractor, text="Mon message d'essai")
    theirs = factories.chat_message(his_group, technicien, text="Message du technicien")
    url = reverse("chat:retract", args=[his_group.pk, theirs.pk])
    assert subcontractor_client.post(url).status_code == 403
    theirs.refresh_from_db()
    assert not theirs.is_retracted
    url = reverse("chat:retract", args=[his_group.pk, his.pk])
    assert subcontractor_client.post(url).status_code == 302
    his.refresh_from_db()
    assert his.is_retracted


def test_the_office_pages_of_the_groups_are_refused(subcontractor_client, his_group):
    before = Group.objects.count()
    for name, args, method in (
        ("chat:all", [], "get"),
        ("chat:create", [], "get"),
        ("chat:create", [], "post"),
        ("chat:join", [his_group.pk], "post"),
        ("chat:archive", [his_group.pk], "post"),
        ("chat:reactivate", [his_group.pk], "post"),
    ):
        data = {"name": "Groupe d'essai"} if method == "post" else {}
        response = getattr(subcontractor_client, method)(reverse(name, args=args), data)
        assert response.status_code == 403, name
    his_group.refresh_from_db()
    assert his_group.is_active
    assert Group.objects.count() == before
