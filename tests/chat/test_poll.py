"""Rafraîchissement de la conversation (US2 ; FR-011, FR-019, D-236, research.md R2, R3).

Les messages d'après le dernier montré, sans doublon ni oubli, avec leur séparateur de jour ;
les retraits parmi les messages affichés ; « écriture possible » ; requête passive : elle ne
prolonge jamais la session.
"""

import json
from datetime import timedelta

import pytest
from django.conf import settings
from django.contrib.sessions.models import Session
from django.urls import reverse
from django.utils import timezone

from apps.chat import services, unread
from apps.chat.models import Message
from tests import factories
from tests.files import image_bytes

pytestmark = pytest.mark.django_db
COOKIE = settings.SESSION_COOKIE_NAME


def _poll(client, group, **params) -> dict:
    response = client.get(reverse("chat:poll", args=[group.pk]), params)
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    return json.loads(response.content)


def test_only_the_messages_after_the_last_shown(login_client, bureau, technicien, group):
    first = factories.chat_message(group, bureau, text="Déjà affiché")
    second = factories.chat_message(group, bureau, text="Nouveau")
    payload = _poll(login_client(technicien), group, apres=first.id, depuis=first.id)
    assert set(payload) == {"html", "last", "more", "retracted", "thumbs", "writable", "notice"}
    assert "Nouveau" in payload["html"] and "Déjà affiché" not in payload["html"]
    assert payload["last"] == second.id
    assert payload["more"] is False
    assert payload["retracted"] == []
    assert (payload["writable"], payload["notice"]) == (True, "")


def test_nothing_new_keeps_the_real_last_message(login_client, bureau, technicien, group):
    message = factories.chat_message(group, bureau, text="Seul")
    client = login_client(technicien)
    payload = _poll(client, group, apres=message.id)
    assert (payload["html"], payload["last"]) == ("", message.id)
    payload = _poll(client, group, apres=message.id + 500)  # nombre faux envoyé par une page
    assert (payload["html"], payload["last"]) == ("", message.id)
    assert _poll(client, group, apres="abc")["last"] == message.id


def test_at_most_100_new_messages_then_the_rest(login_client, bureau, technicien, group):
    messages = [factories.chat_message(group, bureau, text=f"n°{i:03d}") for i in range(150)]
    client = login_client(technicien)
    payload = _poll(client, group, apres=0)
    assert payload["more"] is True
    assert payload["last"] == messages[99].id
    assert payload["html"].count('class="chat-msg') == 100
    payload = _poll(client, group, apres=payload["last"])
    assert payload["more"] is False
    assert payload["last"] == messages[-1].id
    assert payload["html"].count('class="chat-msg') == 50


def test_retracted_messages_among_those_shown(login_client, bureau, technicien, group):
    old, shown, later = (factories.chat_message(group, bureau, text=t) for t in "abc")
    for message in (old, shown):
        services.retract(group, message.pk, actor=bureau)
    payload = _poll(login_client(technicien), group, apres=later.id, depuis=shown.id)
    assert payload["retracted"] == [shown.id]


def test_the_first_new_message_of_a_day_carries_its_separator(
    login_client, bureau, technicien, group
):
    before = factories.chat_message(group, bureau, text="Hier soir")
    Message.objects.filter(pk=before.pk).update(created_at=timezone.now() - timedelta(days=1))
    factories.chat_message(group, bureau, text="Ce matin")
    factories.chat_message(group, bureau, text="Plus tard")
    payload = _poll(login_client(technicien), group, apres=before.id)
    assert payload["html"].count('class="chat-day"') == 1
    assert payload["html"].index("chat-day") < payload["html"].index("Ce matin")


def test_an_archived_group_says_it_is_read_only(login_client, direction, technicien, group):
    services.archive(group, actor=direction)
    payload = _poll(login_client(technicien), group, apres=0)
    assert (payload["writable"], payload["notice"]) == (False, services.ARCHIVED)


def test_a_page_in_use_marks_read_a_page_left_alone_does_not(
    login_client, bureau, technicien, group
):
    message = factories.chat_message(group, bureau, text="Pendant la lecture")
    client = login_client(technicien)
    _poll(client, group, apres=0, actif="0")
    membership = group.memberships.get(user=technicien)
    assert (membership.last_read_id, membership.present_until) == (0, None)
    assert unread.total(technicien) == 1
    _poll(client, group, apres=0, actif="1")
    membership.refresh_from_db()
    assert membership.last_read_id == message.id
    assert membership.present_until > timezone.now()
    assert unread.total(technicien) == 0


def test_reading_never_goes_back(login_client, bureau, technicien, group):
    messages = [factories.chat_message(group, bureau, text=f"n°{i}") for i in range(150)]
    client = login_client(technicien)
    _poll(client, group, apres=messages[-2].id, actif="1")  # page à jour : tout est lu
    _poll(client, group, apres=0, actif="1")  # vieil onglet : ses 100 premiers seulement
    assert group.memberships.get(user=technicien).last_read_id == messages[-1].id


def test_polling_never_extends_the_session(login_client, technicien, bureau, group):
    factories.chat_message(group, technicien, text="Mon message")  # avec son formulaire
    factories.chat_message(group, bureau, text="Le sien")
    client = login_client(technicien)
    key = client.session.session_key
    Session.objects.filter(session_key=key).update(expire_date=timezone.now() + timedelta(days=2))
    before = Session.objects.get(session_key=key).expire_date
    for active in ("0", "1"):
        response = client.get(reverse("chat:poll", args=[group.pk]), {"apres": 0, "actif": active})
        assert response.status_code == 200
        assert COOKIE not in response.cookies
    response = client.post(reverse("chat:away", args=[group.pk]))
    assert response.status_code == 204
    assert COOKIE not in response.cookies
    assert Session.objects.get(session_key=key).expire_date == before
    assert group.memberships.get(user=technicien).present_until is None


def test_a_photo_brought_by_the_refresh_never_extends_the_session(
    login_client, technicien, bureau, group
):
    """Le navigateur charge seul la vignette d'une photo apportée par le rafraîchissement : une
    conversation laissée ouverte ne garde pas la session en vie (TM-039, revue de sécurité)."""
    photo = factories.chat_file(
        factories.chat_message(group, bureau, text=""),
        name="photo-fictive.jpg",
        content=image_bytes("JPEG", (900, 600)),
    )
    client = login_client(technicien)
    key = client.session.session_key
    Session.objects.filter(session_key=key).update(expire_date=timezone.now() + timedelta(days=2))
    before = Session.objects.get(session_key=key).expire_date
    response = client.get(reverse("chat:thumb", args=[photo.pk]))
    assert response.status_code == 200
    assert response["Content-Type"] == "image/jpeg"
    assert COOKIE not in response.cookies
    assert Session.objects.get(session_key=key).expire_date == before
