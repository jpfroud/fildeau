"""Les photos d'un groupe s'ouvrent en grand dans l'application, l'une après l'autre (recette du
22.12.2026, R33-2, D-679) : mêmes droits que leur fichier, et « Fermer » revient au message.
Données fictives."""

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.chat import services as chat
from apps.chat.models import PAGE_SIZE, Message
from tests import factories
from tests.files import image_bytes

pytestmark = pytest.mark.django_db


def _photo(message, name="photo.jpg", position=0):
    content = image_bytes("JPEG", (40, 30))
    return factories.chat_file(message, name=name, content=content, position=position)


def _open(photo) -> str:
    return reverse("chat:photo_open", args=[photo.pk])


def test_the_photos_of_a_group_follow_one_another(login_client, technicien, technicien_b, group):
    """Celles de tous les messages, dans l'ordre de la conversation, sans les documents ni les
    messages retirés."""
    one = factories.chat_message(group, technicien, text="")
    first, second = _photo(one), _photo(one, "autre.jpg", 1)
    gone = factories.chat_message(group, technicien, text="")
    _photo(gone, "retiree.jpg")
    Message.objects.filter(pk=gone.pk).update(retracted_at=timezone.now(), text="")
    two = factories.chat_message(group, technicien_b, text="")
    factories.chat_file(two, name="plan.pdf")
    third = _photo(two, "derniere.jpg", 1)
    client = login_client(technicien_b)
    page = client.get(_open(second)).content.decode()
    assert "<h1>Secrétariat</h1>" in page and "2 sur 3" in page
    assert f'href="{_open(first)}" rel="prev"' in page
    assert f'href="{_open(third)}" rel="next"' in page
    conversation = reverse("chat:conversation", args=[group.pk])
    assert f'href="{conversation}#m{one.pk}" data-viewer-close="lien"' in page
    assert f'href="{_open(first)}"' in client.get(conversation).content.decode()


def test_closing_an_older_photo_finds_its_message(login_client, technicien, group):
    """Un message plus ancien que ceux que la conversation montre en s'ouvrant."""
    old = factories.chat_message(group, technicien, text="")
    photo = _photo(old)
    for rank in range(PAGE_SIZE):
        factories.chat_message(group, technicien, text=f"Suite {rank}")
    client = login_client(technicien)
    page = client.get(_open(photo)).content.decode()
    place = reverse("chat:conversation", args=[group.pk]) + f"?avant={old.pk + 1}"
    assert f'href="{place}#m{old.pk}"' in page
    assert f'id="m{old.pk}"' in client.get(place).content.decode()


def test_who_may_open_them(login_client, technicien, technicien_b, outsider, direction, group):
    message = factories.chat_message(group, technicien, text="")
    photo, plan = _photo(message), factories.chat_file(message, name="plan.pdf", position=1)
    member = login_client(technicien_b)
    assert member.get(_open(photo)).status_code == 200
    assert member.get(_open(plan)).status_code == 404
    for stranger in (outsider, direction):
        assert login_client(stranger).get(_open(photo)).status_code == 403
    Message.objects.filter(pk=message.pk).update(retracted_at=timezone.now(), text="")
    assert member.get(_open(photo)).status_code == 404


def test_a_subcontractor_sees_the_photos_since_his_arrival(login_client, bureau, technicien):
    from tests.subcontractors.conftest import activate_two_factor

    group = chat.linked_create(actor=bureau, name="CH-2099-011 · Villa Une", members=[technicien])
    before = _photo(factories.chat_message(group, technicien, text=""), "ancienne.jpg")
    person = factories.subcontractor(factories.company(bureau))
    activate_two_factor(person)
    chat.linked_add(group, actor=bureau, users=[person])
    after = _photo(factories.chat_message(group, technicien, text=""), "nouvelle.jpg")
    client = login_client(person)
    assert client.get(_open(before)).status_code == 403
    page = client.get(_open(after)).content.decode()
    assert "<h1>Villa Une</h1>" in page and _open(before) not in page and " sur " not in page
