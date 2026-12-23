"""Droits des groupes (FR-002, FR-002a, FR-003, FR-020, SC-002, TM-035).

Chaque adresse d'un groupe répond 403 à qui n'en est pas membre, Direction comprise (sauf la
page des membres et « M'ajouter », FR-002a), et 404 pour un groupe inconnu. Les adresses sont
lues dans l'URLconf : une adresse ajoutée sans être classée ici fait échouer le test.
"""

import pytest
from django.urls import URLPattern, reverse

from apps.chat import services, urls
from apps.chat.models import Group
from tests import factories
from tests.files import image_bytes

pytestmark = pytest.mark.django_db

# Adresses d'un groupe réservées à ses membres, Direction comprise, et leur méthode.
MEMBER_ONLY = {
    "conversation": "get",
    "poll": "get",
    "older": "get",
    "send": "post",
    "away": "post",
    "mute": "post",
    "retract": "post",
    "thumbs_up": "post",
    "file": "get",
    "photo_open": "get",
    "thumb": "get",
}
# Direction seulement (politique de la vue), membre du groupe ou non.
DIRECTION_ONLY = {"join", "archive", "reactivate"}
LISTS = {"groups", "all", "create"}
MEMBERS = "members"
# « Retirer » depuis le compte d'une personne (FR-031) : tests/accounts/test_role_change.py.
FROM_AN_ACCOUNT = {"take_out"}
UNKNOWN = 10_000


@pytest.fixture
def photo(group, technicien):
    """Photo d'un message du groupe : l'adresse du fichier, en grand, de sa vignette, du retrait."""
    message = factories.chat_message(group, technicien, text="Photo du compteur")
    return factories.chat_file(message, name="compteur.jpg", content=image_bytes("JPEG"))


def _url(name, group_id, photo, *, file_id=None) -> str:
    if name in ("file", "photo_open", "thumb"):
        return reverse(f"chat:{name}", args=[file_id or photo.pk])
    if name in ("retract", "thumbs_up"):
        return reverse(f"chat:{name}", args=[group_id, photo.message_id])
    return reverse(f"chat:{name}", args=[group_id])


def _call(client, name, group_id, photo, **extra):
    return getattr(client, MEMBER_ONLY[name])(_url(name, group_id, photo, **extra))


def test_every_route_of_the_groups_is_classified():
    names = {pattern.name for pattern in urls.urlpatterns if isinstance(pattern, URLPattern)}
    assert names == set(MEMBER_ONLY) | DIRECTION_ONLY | LISTS | {MEMBERS} | FROM_AN_ACCOUNT


@pytest.mark.parametrize("name", sorted(MEMBER_ONLY))
def test_a_non_member_gets_403_and_nothing_of_the_group(login_client, outsider, group, photo, name):
    response = _call(login_client(outsider), name, group.pk, photo)
    assert response.status_code == 403
    assert group.name.encode() not in response.content
    assert b"compteur" not in response.content


@pytest.mark.parametrize("name", sorted(MEMBER_ONLY))
def test_the_direction_outside_the_group_gets_403_too(login_client, direction, group, photo, name):
    response = _call(login_client(direction), name, group.pk, photo)
    assert response.status_code == 403


@pytest.mark.parametrize("name", sorted(MEMBER_ONLY))
def test_a_removed_member_gets_403(login_client, bureau, technicien, group, photo, name):
    services.remove_member(group, actor=bureau, user=technicien)
    response = _call(login_client(technicien), name, group.pk, photo)
    assert response.status_code == 403


@pytest.mark.parametrize("name", sorted(MEMBER_ONLY))
def test_an_unknown_group_or_file_is_404(login_client, technicien, group, photo, name):
    response = _call(
        login_client(technicien), name, group.pk + UNKNOWN, photo, file_id=photo.pk + UNKNOWN
    )
    assert response.status_code == 404


@pytest.mark.parametrize("name", sorted(DIRECTION_ONLY))
@pytest.mark.parametrize("who", ["bureau", "technicien"])
def test_only_the_direction_joins_archives_or_reactivates(request, login_client, group, name, who):
    client = login_client(request.getfixturevalue(who))
    response = client.post(reverse(f"chat:{name}", args=[group.pk]))
    assert response.status_code == 403
    group.refresh_from_db()
    assert group.is_active


@pytest.mark.parametrize("name", sorted(DIRECTION_ONLY | {MEMBERS}))
def test_direction_routes_on_an_unknown_group_are_404(login_client, direction, name):
    response = login_client(direction).post(reverse(f"chat:{name}", args=[UNKNOWN]))
    assert response.status_code == 404


def test_the_members_page_is_for_members_and_the_direction(
    login_client, outsider, direction, technicien, group
):
    url = reverse("chat:members", args=[group.pk])
    assert login_client(outsider).get(url).status_code == 403
    assert login_client(technicien).get(url).status_code == 200
    page = login_client(direction).get(url)
    assert page.status_code == 200
    assert "Tom Terrain" in page.content.decode()


def test_an_office_account_outside_the_group_cannot_see_or_change_it(
    login_client, make_user, technicien_b, group
):
    other = make_user("bureau.b.test", role="bureau", first_name="Noé", last_name="Nouveau")
    client = login_client(other)
    url = reverse("chat:members", args=[group.pk])
    assert client.get(url).status_code == 403
    response = client.post(url, {"action": "remove", "user": technicien_b.pk})
    assert response.status_code == 403
    assert group.memberships.filter(user=technicien_b).exists()


@pytest.mark.parametrize(
    "data",
    [
        {"action": "rename", "name": "Autre nom"},
        {"action": "remove", "user": "technicien_b"},
        {"action": "add", "members": "outsider"},
    ],
    ids=["rename", "remove", "add"],
)
def test_a_technician_member_cannot_manage_the_group(
    request, login_client, technicien, outsider, group, data
):
    data = {
        key: request.getfixturevalue(value).pk if key in ("user", "members") else value
        for key, value in data.items()
    }
    response = login_client(technicien).post(reverse("chat:members", args=[group.pk]), data)
    assert response.status_code == 403
    group.refresh_from_db()
    assert group.name == "Secrétariat"
    assert group.memberships.count() == 3


@pytest.mark.parametrize("value", ["abc", "²", "", "12abc", "9" * 5000])
def test_a_malformed_person_to_remove_is_refused_without_error(login_client, bureau, group, value):
    """Formulaire « Retirer » trafiqué : refus (400), jamais une erreur 500 (revue GStack)."""
    response = login_client(bureau).post(
        reverse("chat:members", args=[group.pk]), {"action": "remove", "user": value}
    )
    assert response.status_code == 400
    assert group.memberships.count() == 3


def test_the_list_of_all_groups_is_for_the_direction_and_shows_no_message(
    login_client, bureau, technicien, direction, group
):
    factories.chat_message(group, technicien, text="Texte réservé au groupe")
    url = reverse("chat:all")
    assert login_client(bureau).get(url).status_code == 403
    assert login_client(technicien).get(url).status_code == 403
    page = login_client(direction).get(url).content.decode()
    assert "Secrétariat" in page
    assert "Texte réservé" not in page


def test_a_technician_cannot_create_a_group(login_client, technicien):
    client = login_client(technicien)
    assert client.get(reverse("chat:create")).status_code == 403
    response = client.post(reverse("chat:create"), {"name": "Groupe du terrain"})
    assert response.status_code == 403
    assert not Group.objects.filter(name="Groupe du terrain").exists()


def test_the_list_shows_only_ones_own_groups(login_client, outsider, technicien, group):
    assert "Secrétariat" not in login_client(outsider).get(reverse("chat:groups")).content.decode()
    assert "Secrétariat" in login_client(technicien).get(reverse("chat:groups")).content.decode()
