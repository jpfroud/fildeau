"""Conversation (US2, US4 ; FR-007, FR-010, FR-016, FR-019) : les 50 derniers messages, les
précédents par 50, tout marqué lu à l'ouverture, liens sûrs, lignes d'information."""

import json
import uuid
from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.chat import display, services, unread
from apps.chat.forms import write_to
from apps.chat.models import Message
from apps.interventions.models import MAX_ATTACHMENT_SIZE
from apps.notifications.models import Kind as NotificationKind
from apps.notifications.models import Notification
from tests import factories

pytestmark = pytest.mark.django_db


def _many(group, author, count, start=1) -> list[Message]:
    return [
        factories.chat_message(group, author, text=f"Message n°{index:03d}")
        for index in range(start, start + count)
    ]


def _page(client, group, **params) -> str:
    response = client.get(reverse("chat:conversation", args=[group.pk]), params)
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    return response.content.decode()


def test_the_file_field_gives_its_limit_to_the_script(login_client, technicien, group):
    """Constat R52-1 : un fichier trop lourd est dit dès son choix, avant l'envoi, avec les
    limites de L7 (vidéos et total compris) ; le serveur refait le contrôle."""
    page = _page(login_client(technicien), group)
    assert f'data-max-file="{MAX_ATTACHMENT_SIZE}"' in page
    assert 'data-max-video="' in page and 'data-max-total="' in page


def test_opening_shows_the_last_50_and_marks_everything_read(
    login_client, bureau, technicien, group
):
    messages = _many(group, bureau, 60)
    services.post(group, author=bureau, text="Message n°061", token=uuid.uuid4())
    assert unread.total(technicien) == 61
    page = _page(login_client(technicien), group)
    assert "Message n°061" in page and "Message n°012" in page
    assert "Message n°011" not in page
    assert f'?avant={messages[11].id}"' in page  # « Messages précédents »
    assert "data-poll=" in page and "data-compose" in page
    # Envoyée par son script : ni contrôle avant l'envoi, ni saisie gardée pendant la frappe (C2).
    assert "data-compose data-own-send>" in page
    assert unread.total(technicien) == 0
    membership = group.memberships.get(user=technicien)
    assert membership.last_read_id == Message.objects.latest("id").id
    assert membership.present_until > timezone.now()
    line = Notification.objects.get(recipient=technicien, kind=NotificationKind.CHAT_MESSAGE)
    assert line.read_at is not None


def test_earlier_messages_by_50_without_script_and_without_reading(
    login_client, bureau, technicien, group
):
    messages = _many(group, bureau, 120)
    client = login_client(technicien)
    page = _page(client, group, avant=messages[70].id)
    assert "Message n°021" in page and "Message n°070" in page
    assert "Message n°020" not in page and "Message n°071" not in page
    assert "Revenir aux derniers messages" in page
    assert f'?avant={messages[20].id}"' in page
    assert "data-poll=" not in page and "data-compose" not in page
    assert unread.total(technicien) == 120
    first = _page(client, group, avant=messages[20].id)
    assert "Message n°001" in first and "Messages précédents" not in first


def test_earlier_messages_for_the_script(login_client, bureau, technicien, group):
    messages = _many(group, bureau, 60)
    client = login_client(technicien)
    url = reverse("chat:older", args=[group.pk])
    payload = json.loads(client.get(url, {"avant": messages[10].id}).content)
    assert payload["oldest"] == messages[0].id
    assert payload["more"] is False
    assert "Message n°001" in payload["html"] and "Message n°011" not in payload["html"]
    payload = json.loads(client.get(url, {"avant": messages[59].id + 1}).content)
    assert payload["oldest"] == messages[10].id
    assert payload["more"] is True
    assert client.get(url).status_code == 400
    assert client.get(url, {"avant": "abc"}).status_code == 400


def test_text_is_escaped_and_only_web_addresses_become_links(login_client, bureau, technicien):
    group = factories.chat_group(bureau, technicien, name="<b>Chantier</b>")
    factories.chat_message(
        group, bureau, text='Plan : https://exemple.ch/plan?id=1 <img src=x onerror="alert(1)">'
    )
    page = _page(login_client(technicien), group)
    assert '<a href="https://exemple.ch/plan?id=1" rel="noopener noreferrer"' in page
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in page
    assert "<img src=x" not in page
    assert "&lt;b&gt;Chantier&lt;/b&gt;" in page
    assert "<b>Chantier</b>" not in page


def test_own_messages_others_and_information_lines(login_client, bureau, technicien, technicien_b):
    group = services.create_group(actor=bureau, name="Équipe", members=[technicien])
    services.add_members(group, actor=bureau, users=[technicien_b])
    factories.chat_message(group, technicien, text="Le mien")
    factories.chat_message(group, bureau, text="Le sien")
    page = _page(login_client(technicien), group)
    assert "Basile B. a créé le groupe" in page
    assert "Basile B. a ajouté Lou L." in page
    assert page.count("chat-msg--mine") == 1
    assert '<p class="chat-author">Vous</p>' in page
    assert '<p class="chat-author">Basile B.</p>' in page
    assert "3 membres" in page


def test_a_separator_opens_each_day(login_client, bureau, technicien, group):
    old, yesterday, today = _many(group, bureau, 3)
    now = timezone.now()
    Message.objects.filter(pk=old.pk).update(created_at=now - timedelta(days=3))
    Message.objects.filter(pk=yesterday.pk).update(created_at=now - timedelta(days=1))
    page = _page(login_client(technicien), group)
    assert page.count('class="chat-day"') == 3
    assert "Hier" in page and "Aujourd&#x27;hui" in page


def test_an_older_day_is_written_in_the_long_form():
    """A-F11 (D-393) : « Lundi 14.12.2026 », comme le reste de l'application."""
    today = date(2026, 12, 21)
    assert display.day_label(today, today) == "Aujourd'hui"
    assert display.day_label(date(2026, 12, 20), today) == "Hier"
    assert display.day_label(date(2026, 12, 14), today) == "Lundi 14.12.2026"
    assert display.day_label(date(2025, 12, 31), today) == "Mercredi 31.12.2025"


def test_a_retracted_message_and_its_menu(login_client, bureau, technicien, group):
    gone = factories.chat_message(group, bureau, text="Texte effacé")
    services.retract(group, gone.pk, actor=bureau)
    mine = factories.chat_message(group, technicien, text="À retirer peut-être")
    page = _page(login_client(technicien), group)
    assert "Texte effacé" not in page
    assert "Message retiré" in page
    assert page.count('<summary class="i-more" title="Actions du message">') == 1
    assert reverse("chat:retract", args=[group.pk, mine.pk]) in page


def test_muting_is_personal_and_said_on_the_page(login_client, technicien, technicien_b, group):
    client = login_client(technicien)
    url = reverse("chat:mute", args=[group.pk])
    response = client.post(url, {"muted": "1"})
    assert response["Location"] == reverse("chat:conversation", args=[group.pk])
    assert group.memberships.get(user=technicien).muted
    assert not group.memberships.get(user=technicien_b).muted
    page = _page(client, group)
    assert "Notifications coupées pour ce groupe" in page
    assert 'Rétablir les notifications<span class="visually-hidden"> de ce groupe</span>' in page
    client.post(url, {"muted": "0"})
    assert not group.memberships.get(user=technicien).muted


def test_the_script_mutes_without_leaving_the_page(login_client, technicien, group):
    """R53-2 : le script demande du JSON et change le bouton sur place (la page rechargée
    redescendait au dernier message) ; mêmes mots que la page, aucun message en retard ensuite."""
    client = login_client(technicien)
    url = reverse("chat:mute", args=[group.pk])
    as_json = {"HTTP_ACCEPT": "application/json"}
    answer = client.post(url, {"muted": "1"}, **as_json)
    assert answer.status_code == 200 and answer["Cache-Control"] == "no-store"
    body = answer.json()
    assert body["muted"] is True and group.memberships.get(user=technicien).muted
    page = _page(client, group)
    assert f'{body["button"]}<span class="visually-hidden"> de ce groupe</span>' in page
    assert f'<p class="hint chat-muted-hint" data-mute-line>{body["line"]}</p>' in page
    assert "Notifications de ce groupe coupées." not in page
    body = client.post(url, {"muted": "0"}, **as_json).json()
    assert body == {
        "muted": False,
        "button": "Couper les notifications",
        "line": "Notifications de ce groupe rétablies.",
    }
    assert not group.memberships.get(user=technicien).muted
    page = _page(client, group)
    assert '<p class="hint chat-muted-hint" data-mute-line hidden></p>' in page


def test_an_archived_group_reads_without_writing(login_client, direction, technicien, group):
    factories.chat_message(group, technicien, text="Avant l'archivage")
    services.archive(group, actor=direction)
    page = _page(login_client(technicien), group)
    assert "Avant l&#x27;archivage" in page
    assert "Ce groupe est archivé" in page
    assert "data-compose" not in page and "data-poll=" not in page
    assert "Actions du message" not in page


def test_the_head_has_one_way_to_the_members_and_a_written_mute_button(
    login_client, technicien, group
):
    """G16 et G2 (D-433) : un seul lien vers les membres, un bouton écrit pour couper les
    notifications du groupe (plus de cloche comme la cloche générale), une info-bulle sur le
    retour et le nom du groupe dans le champ d'écriture."""
    page = _page(login_client(technicien), group)
    members = reverse("chat:members", args=[group.pk])
    assert page.count(f'href="{members}"') == 1
    assert 'title="Retour aux groupes"' in page
    assert page.count(f'action="{reverse("chat:mute", args=[group.pk])}"') == 1
    assert 'Couper les notifications<span class="visually-hidden"> de ce groupe</span>' in page
    assert "chat-tool" not in page  # plus de cloche du groupe comme la cloche générale
    assert f'placeholder="{escape(write_to(group.name))}"' in page
    assert 'placeholder="Écrire à Secrétariat"' in page


def test_icons_say_their_name_on_hover_and_the_body_follows_the_head(
    login_client, technicien, group
):
    """V-G16 (décision 17, I-23) : le trombone, « Envoyer » et les trois points d'un message
    disent leur nom à la souris, le même que celui lu par les lecteurs d'écran. TAB-G16
    (D-587) : messages et champ dans la colonne qui suit l'en-tête."""
    factories.chat_message(group, technicien, text="Le mien")
    page = _page(login_client(technicien), group)
    assert (
        'title="Joindre des photos, des documents (PDF) ou des vidéos, 10 au plus">'
        '<span class="visually-hidden">Joindre des photos, des documents (PDF) ou des vidéos, '
        "10 au plus</span>"
    ) in page
    assert 'title="Envoyer"><span class="visually-hidden">Envoyer</span>' in page
    assert (
        '<summary class="i-more" title="Actions du message">'
        '<span class="visually-hidden">Actions du message</span></summary>'
    ) in page
    head, body = page.index('class="chat-head"'), page.index('<div class="chat-body">')
    assert head < body < page.index('class="chat-thread"') < page.index("data-compose")


def test_the_field_names_the_group_without_the_worksite_number():
    """R40-1 : « Écrire à « CH-2026-003 · Résidence… » » prenait deux lignes et ne disait que la
    moitié du nom ; le nom entier part à la page, le style le coupe sur une ligne."""
    assert write_to("CH-2026-003 · Résidence du Préau") == "Écrire à Résidence du Préau"
    name = "Ancien chantier Parc des Eaux-Vives, étape 2"
    assert write_to(name) == f"Écrire à {name}"
