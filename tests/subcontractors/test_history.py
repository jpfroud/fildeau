"""Historique d'un groupe depuis l'arrivée du sous-traitant (spec 018, T040 ; revue R5, FR-018,
SC-008).

Ajouté à un groupe qui a déjà des messages, des fichiers et des lignes d'information, le
sous-traitant ne voit rien d'avant son arrivée : ni la dernière page, ni la relève, ni les
messages précédents, ni l'aperçu de la liste des groupes, ni les non-lus ; un fichier d'avant
lui est refusé. Retiré puis rajouté, il repart de sa nouvelle arrivée. Un employé ajouté plus
tard voit toute la conversation. Données fictives.
"""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.chat import services as chat
from apps.chat import unread
from apps.chat.models import Membership, Message, MessageFile, ThumbsUp
from apps.interventions.colors import short_name
from tests import factories
from tests.files import image_bytes

pytestmark = pytest.mark.django_db

OLD_TEXT = "Ancien message du chantier"
NEW_TEXT = "Nouveau message du chantier"


def fill(group, bureau, technicien, *, count=1) -> None:
    """Ce qui précède l'arrivée : messages (un avec un PDF et une photo), un message retiré et
    des lignes d'information (création, ajout, nom changé)."""
    old = factories.chat_message(group, technicien, text=OLD_TEXT)
    factories.chat_file(old, name="ancien-plan.pdf")
    factories.chat_file(
        old, name="ancienne-photo.jpg", content=image_bytes("JPEG", (40, 30)), position=1
    )
    for number in range(count - 1):
        factories.chat_message(group, technicien, text=f"Autre ancien message {number}")
    factories.chat_message(group, technicien, text="", retracted_at=timezone.now())
    chat.rename(group, actor=bureau, name=f"{group.name} bis")


@pytest.fixture
def arrived(bureau, technicien, subcontractor):
    """Groupe d'un chantier rempli avant l'arrivée du sous-traitant, puis un message après."""
    group = chat.linked_create(actor=bureau, name="CH-2099-010 · Villa Une", members=[technicien])
    fill(group, bureau, technicien)
    chat.linked_add(group, actor=bureau, users=[subcontractor])
    factories.chat_message(group, technicien, text=NEW_TEXT)
    return group


def page_of(client, group, **params) -> str:
    response = client.get(reverse("chat:conversation", args=[group.pk]), params)
    assert response.status_code == 200
    return response.content.decode()


def poll_of(client, group, **params) -> dict:
    response = client.get(reverse("chat:poll", args=[group.pk]), params)
    assert response.status_code == 200
    return response.json()


def assert_nothing_from_before(text, technicien) -> None:
    for before in (OLD_TEXT, "ancien-plan.pdf", "ancienne-photo.jpg", "a renommé le groupe"):
        assert before not in text
    assert f"a ajouté {short_name(technicien)}" not in text


def test_the_last_page_starts_at_his_arrival(
    subcontractor_client, technicien, subcontractor, arrived
):
    page = page_of(subcontractor_client, arrived)
    assert NEW_TEXT in page
    assert f"a ajouté {short_name(subcontractor)}" in page
    assert_nothing_from_before(page, technicien)


def test_the_refresh_and_the_older_messages_show_nothing_from_before(
    subcontractor_client, technicien, arrived
):
    for params in ({"apres": 0, "depuis": 1}, {"apres": 0, "depuis": 1, "actif": 1}):
        poll = poll_of(subcontractor_client, arrived, **params)
        assert NEW_TEXT in poll["html"]
        assert_nothing_from_before(poll["html"], technicien)
        assert poll["retracted"] == []
    newest = Message.objects.filter(group=arrived).latest("id").id
    older = subcontractor_client.get(reverse("chat:older", args=[arrived.pk]), {"avant": newest})
    assert_nothing_from_before(older.json()["html"], technicien)
    assert older.json()["more"] is False
    assert_nothing_from_before(page_of(subcontractor_client, arrived, avant=newest), technicien)
    first = Message.objects.filter(group=arrived).earliest("id").id
    assert poll_of(subcontractor_client, arrived, apres=newest)["last"] == newest
    from_first = poll_of(subcontractor_client, arrived, apres=first)
    assert from_first["last"] == newest
    assert_nothing_from_before(from_first["html"], technicien)


def test_the_group_list_and_the_unread_count_start_at_his_arrival(
    subcontractor_client, technicien, subcontractor, arrived
):
    assert unread.per_group(subcontractor, [arrived.pk]) == {arrived.pk: 1}
    page = subcontractor_client.get(reverse("chat:groups")).content.decode()
    assert NEW_TEXT in page
    assert_nothing_from_before(page, technicien)


def test_a_file_from_before_is_refused_a_new_one_served(subcontractor_client, technicien, arrived):
    old_pdf = MessageFile.objects.get(original_name="ancien-plan.pdf")
    old_photo = MessageFile.objects.get(original_name="ancienne-photo.jpg")
    assert subcontractor_client.get(reverse("chat:file", args=[old_pdf.pk])).status_code == 403
    assert subcontractor_client.get(reverse("chat:thumb", args=[old_photo.pk])).status_code == 403
    large = reverse("chat:photo_open", args=[old_photo.pk])
    assert subcontractor_client.get(large).status_code == 403
    new = factories.chat_message(arrived, technicien, text="")
    new_pdf = factories.chat_file(new, name="nouveau-plan.pdf")
    new_photo = factories.chat_file(
        new, name="nouvelle-photo.jpg", content=image_bytes("JPEG", (40, 30)), position=1
    )
    assert subcontractor_client.get(reverse("chat:file", args=[new_pdf.pk])).status_code == 200
    assert subcontractor_client.get(reverse("chat:thumb", args=[new_photo.pk])).status_code == 200


def test_removed_then_added_again_he_starts_from_the_new_arrival(
    subcontractor_client, bureau, technicien, subcontractor, arrived
):
    chat.linked_remove(arrived, actor=bureau, user=subcontractor)
    factories.chat_message(arrived, technicien, text="Message pendant son absence")
    chat.linked_add(arrived, actor=bureau, users=[subcontractor])
    page = page_of(subcontractor_client, arrived)
    assert "Message pendant son absence" not in page
    assert NEW_TEXT not in page
    assert f"a retiré {short_name(subcontractor)}" not in page
    assert page.count(f"a ajouté {short_name(subcontractor)}") == 1
    assert_nothing_from_before(page, technicien)


def test_an_employee_added_later_reads_the_whole_conversation(
    login_client, bureau, technicien, technicien_b, arrived
):
    chat.add_members(arrived, actor=bureau, users=[technicien_b])
    client = login_client(technicien_b)
    page = page_of(client, arrived)
    assert OLD_TEXT in page and "ancien-plan.pdf" in page and NEW_TEXT in page
    assert len(poll_of(client, arrived, apres=0, depuis=1)["retracted"]) == 1
    old_pdf = MessageFile.objects.get(original_name="ancien-plan.pdf")
    assert client.get(reverse("chat:file", args=[old_pdf.pk])).status_code == 200


def test_his_reads_do_not_grow_with_what_came_before(
    subcontractor_client, bureau, technicien, subcontractor
):
    def reads(group) -> list[int]:
        found = []
        for name, params in (("chat:conversation", {}), ("chat:poll", {"apres": 0, "depuis": 1})):
            url = reverse(name, args=[group.pk])
            subcontractor_client.get(url, params)
            with CaptureQueriesContext(connection) as queries:
                assert subcontractor_client.get(url, params).status_code == 200
            found.append(len(queries))
        return found

    groups = []
    for number, count in ((1, 1), (2, 30)):
        group = chat.linked_create(
            actor=bureau, name=f"CH-2099-01{number} · Villa", members=[technicien]
        )
        fill(group, bureau, technicien, count=count)
        chat.linked_add(group, actor=bureau, users=[subcontractor])
        groups.append(group)
    assert reads(groups[0]) == reads(groups[1])


def test_a_thumb_follows_his_history(subcontractor_client, arrived):
    """Revue GStack du lot L7 : le pouce suit son historique comme les fichiers ; un message
    d'avant son arrivée lui est refusé (403, sans rien écrire), un message d'après accepté."""
    old = Message.objects.get(group=arrived, text=OLD_TEXT)
    new = Message.objects.get(group=arrived, text=NEW_TEXT)
    json = {"HTTP_ACCEPT": "application/json"}

    def tap(message):
        url = reverse("chat:thumbs_up", args=[arrived.pk, message.pk])
        return subcontractor_client.post(url, {"pouce": "1"}, **json)

    assert tap(old).status_code == 403
    assert not ThumbsUp.objects.filter(message=old).exists()
    assert tap(new).status_code == 200
    assert ThumbsUp.objects.filter(message=new).count() == 1


def test_the_refresh_gives_no_thumb_from_before(subcontractor_client, bureau, technicien, arrived):
    """Les pouces du rafraîchissement commencent aussi à son arrivée, même quand la plage
    demandée remonte plus haut."""
    old = Message.objects.get(group=arrived, text=OLD_TEXT)
    new = Message.objects.get(group=arrived, text=NEW_TEXT)
    office = Membership.objects.get(group=arrived, user=bureau)
    chat.set_thumbs_up(office, old.pk, on=True)
    chat.set_thumbs_up(office, new.pk, on=True)
    first = Message.objects.filter(group=arrived).earliest("id").id
    thumbs = poll_of(subcontractor_client, arrived, apres=new.pk, depuis=first)["thumbs"]
    assert str(old.pk) not in thumbs
    assert thumbs[str(new.pk)]["count"] == 1
