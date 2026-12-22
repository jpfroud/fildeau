"""Pouce sur un message (spec 012, US7, FR-028 à FR-030 ; lot L7, rang 19 ; D-511, D-517, TM-099).

Un seul par personne et par message d'un autre membre ; ni sur le sien, ni sur une ligne
d'information, un message retiré ou dans un groupe archivé ; aucune notification, aucun non-lu,
aucun journal ; rafraîchi comme les retraits ; un message retiré entre-temps n'est jamais une
erreur (revue R4) ; noms écrits sous la bulle (revue R8).
"""

import pytest
from django.urls import reverse

from apps.chat import display, services
from apps.chat.models import Group, Membership, ThumbsUp
from apps.core.models import AuditEntry
from apps.notifications.models import Notification
from tests import factories

pytestmark = pytest.mark.django_db

JSON = {"HTTP_ACCEPT": "application/json"}


@pytest.fixture
def theirs(group, technicien):
    return factories.chat_message(group, technicien, text="Fuite réparée au 3e")


def url(group, message) -> str:
    return reverse("chat:thumbs_up", args=[group.pk, message.pk])


def put(client, group, message, value="1", **extra):
    return client.post(url(group, message), {"pouce": value}, **(JSON | extra))


def state(answer, message) -> dict:
    return answer.json()["thumbs"][str(message.pk)]


def test_a_member_puts_then_removes_a_thumb(login_client, technicien_b, group, theirs):
    client = login_client(technicien_b)
    answer = put(client, group, theirs)
    assert answer.status_code == 200
    assert answer["Cache-Control"] == "no-store"
    assert state(answer, theirs) == {"count": 1, "mine": True, "names": "Vous", "shown": "Vous"}
    answer = put(client, group, theirs, "0")
    assert state(answer, theirs) == display.NO_THUMBS
    assert not ThumbsUp.objects.exists()


def test_asking_twice_counts_once(login_client, technicien_b, group, theirs):
    client = login_client(technicien_b)
    put(client, group, theirs)
    put(client, group, theirs)
    assert ThumbsUp.objects.filter(message=theirs).count() == 1
    put(client, group, theirs, "0")
    put(client, group, theirs, "0")
    assert not ThumbsUp.objects.exists()


def test_names_come_in_order_two_written_then_the_others_counted(
    login_client, bureau, technicien, technicien_b, direction, group, theirs
):
    factories.chat_member(group, direction)
    for person in (bureau, technicien_b, direction):
        put(login_client(person), group, theirs)
    found = display.thumbs([theirs.pk], viewer=technicien)[theirs.pk]
    assert found["count"] == 3
    assert found["mine"] is False
    assert found["names"] == "Basile B., Lou L., Dana D."
    assert found["shown"] == "Basile B., Lou L. et 1 autre"
    assert display.thumbs([theirs.pk], viewer=technicien_b)[theirs.pk]["names"] == (
        "Basile B., Vous, Dana D."
    )


def test_more_than_one_other_is_counted_in_the_plural():
    shown = display._thumb_state(["A.", "B.", "C.", "D."], mine=False)["shown"]
    assert shown == "A., B. et 2 autres"


@pytest.mark.parametrize("value", ["", "2", "oui"])
def test_a_wrong_value_is_refused(login_client, technicien_b, group, theirs, value):
    assert put(login_client(technicien_b), group, theirs, value).status_code == 400
    assert not ThumbsUp.objects.exists()


def test_not_on_ones_own_message(login_client, technicien, group, theirs):
    assert put(login_client(technicien), group, theirs).status_code == 403
    assert not ThumbsUp.objects.exists()


def test_not_on_an_information_line_nor_a_message_of_another_group(
    login_client, bureau, technicien, technicien_b, group
):
    line = factories.chat_message(group, bureau, text="", kind="event", event="renamed")
    other = factories.chat_group(bureau, technicien)
    elsewhere = factories.chat_message(other, technicien)
    client = login_client(technicien_b)
    assert put(client, group, line).status_code == 404
    assert (
        client.post(
            reverse("chat:thumbs_up", args=[group.pk, elsewhere.pk]), {"pouce": "1"}, **JSON
        ).status_code
        == 404
    )
    assert not ThumbsUp.objects.exists()


def test_a_message_retracted_meanwhile_is_no_error(
    login_client, technicien, technicien_b, group, theirs
):
    services.retract(group, theirs.pk, actor=technicien)
    client = login_client(technicien_b)
    answer = put(client, group, theirs)
    assert answer.status_code == 200
    assert answer.json() == {"retracted": theirs.pk}
    plain = client.post(url(group, theirs), {"pouce": "1"})
    assert plain.status_code == 302
    assert plain["Location"] == reverse("chat:conversation", args=[group.pk])
    assert not ThumbsUp.objects.exists()


def test_an_archived_group_is_read_only(login_client, direction, technicien_b, group, theirs):
    services.archive(group, actor=direction)
    client = login_client(technicien_b)
    answer = put(client, group, theirs)
    assert answer.status_code == 409
    assert answer.json()["writable"] is False
    assert client.post(url(group, theirs), {"pouce": "1"}).status_code == 302
    assert not ThumbsUp.objects.exists()


def test_reading_the_address_is_not_allowed(login_client, technicien_b, group, theirs):
    assert login_client(technicien_b).get(url(group, theirs)).status_code == 405


def test_a_thumb_moves_nothing_else(login_client, bureau, technicien, technicien_b, group, theirs):
    clients = [login_client(technicien_b), login_client(bureau)]  # la connexion se journalise
    group.refresh_from_db()
    before = (group.last_message_at, list(Membership.objects.values_list("pk", "last_read_id")))
    notified, journal = Notification.objects.count(), AuditEntry.objects.count()
    for client in clients:
        put(client, group, theirs)
    group.refresh_from_db()
    after = (group.last_message_at, list(Membership.objects.values_list("pk", "last_read_id")))
    assert after == before
    assert Notification.objects.count() == notified
    assert AuditEntry.objects.count() == journal
    assert Group.objects.get(pk=group.pk).last_message_at == before[0]


def test_retracting_a_message_removes_its_thumbs(
    login_client, technicien, technicien_b, group, theirs
):
    put(login_client(technicien_b), group, theirs)
    services.retract(group, theirs.pk, actor=technicien)
    assert not ThumbsUp.objects.exists()


def test_without_script_the_thumb_returns_to_the_message(login_client, technicien_b, group, theirs):
    answer = login_client(technicien_b).post(url(group, theirs), {"pouce": "1"})
    assert answer.status_code == 302
    assert answer["Location"] == f"{reverse('chat:conversation', args=[group.pk])}#m{theirs.pk}"
    assert ThumbsUp.objects.filter(message=theirs).count() == 1


def _page(client, group) -> str:
    return client.get(reverse("chat:conversation", args=[group.pk])).content.decode()


def test_the_page_shows_the_pressed_thumb_and_the_names(
    login_client, bureau, technicien, technicien_b, group, theirs
):
    put(login_client(technicien_b), group, theirs)
    put(login_client(bureau), group, theirs)
    page = _page(login_client(technicien_b), group)
    assert f'action="{url(group, theirs)}" data-thumbs="{theirs.pk}" data-thumb>' in page
    assert 'aria-pressed="true"' in page
    assert '<input type="hidden" name="pouce" value="0">' in page
    assert 'title="Vous, Basile B."' in page
    assert ">Vous, Basile B.</span>" in page
    author = _page(login_client(technicien), group)
    assert f'<p class="chat-thumbs chat-thumbs--read" data-thumbs="{theirs.pk}">' in author
    assert ">Lou L., Basile B.</span>" in author
    assert "data-thumb>" not in author


def test_no_thumb_is_offered_in_an_archived_group(
    login_client, direction, technicien_b, group, theirs
):
    services.archive(group, actor=direction)
    page = _page(login_client(technicien_b), group)
    assert "data-thumb>" not in page
    assert f'data-thumbs="{theirs.pk}" hidden>' in page


def test_the_refresh_brings_the_thumbs_of_the_messages_shown(
    login_client, bureau, technicien, technicien_b, group, theirs
):
    later = factories.chat_message(group, technicien, text="Et le robinet")
    put(login_client(bureau), group, theirs)
    put(login_client(bureau), group, later)
    poll = reverse("chat:poll", args=[group.pk])
    client = login_client(technicien_b)
    found = client.get(poll, {"apres": later.pk, "depuis": later.pk, "actif": "0"}).json()
    assert found["thumbs"] == {str(later.pk): display._thumb_state(["Basile B."], mine=False)}
    assert client.get(poll, {"apres": later.pk, "actif": "0"}).json()["thumbs"] == {}


def test_thumbs_left_on_a_retracted_message_are_never_shown(
    login_client, bureau, technicien, technicien_b, group, theirs
):
    """Retour arrière : l'ancienne version retire un message sans effacer ses pouces (FR-030,
    revue A6)."""
    put(login_client(bureau), group, theirs)
    services.retract(group, theirs.pk, actor=technicien)
    ThumbsUp.objects.create(message=theirs, user=bureau)  # comme les laisserait l'ancienne version
    assert display.thumbs([theirs.pk], viewer=technicien_b) == {}
    poll = reverse("chat:poll", args=[group.pk])
    found = login_client(technicien_b).get(poll, {"apres": theirs.pk, "depuis": theirs.pk})
    assert found.json()["thumbs"] == {}
    assert f'data-thumbs="{theirs.pk}"' not in _page(login_client(technicien_b), group)
