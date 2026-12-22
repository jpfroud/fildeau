"""Compte qui quitte le Bureau ou la Direction (lot L6, D-549 ; spec 012, FR-031) : dès le nouveau
rôle enregistré, la Direction lit les groupes de discussion dont ce compte est encore membre, avec
« Retirer » pour chacun. Les mêmes groupes sont dans « Encore à son nom », avant un départ comme
après. Comptes, groupes et messages fictifs."""

import html

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts import open_work, roles
from apps.accounts.models import Role
from apps.chat.models import Membership, Message
from apps.core.models import AuditEntry
from tests import factories

pytestmark = pytest.mark.django_db

SAVED = "Compte enregistré. "
# Le Bureau s'utilise après une nouvelle connexion, même en quittant la Direction (D-551).
SAVED_AND_CLOSED = (
    "Compte enregistré et sessions fermées. La personne doit se reconnecter pour utiliser son "
    "nouveau rôle. "
)
WARNING = (
    "Camille Rey reste membre de ses groupes de discussion et lit encore leurs messages : retirez "
    "ce compte de ceux qui ne le concernent plus."
)


@pytest.fixture
def person(make_user):
    """Un compte du bureau, qui va changer de rôle."""
    return make_user("camille.test", role="bureau", first_name="Camille", last_name="Rey")


def _save(client, account, role, **extra):
    data = {"first_name": account.first_name, "last_name": account.last_name, "role": role}
    return client.post(f"/comptes/{account.pk}/", data | extra, follow=True)


def _text(response) -> str:
    return html.unescape(response.content.decode())


def _listing(account) -> str:
    return reverse("accounts:open_work", args=[account.pk])


def _take_out(group, account) -> str:
    return reverse("chat:take_out", args=[group.pk, account.pk])


def _archived(group, actor):
    group.archived_at, group.archived_by = timezone.now(), actor
    group.save(update_fields=["archived_at", "archived_by"])
    return group


# Dès l'enregistrement du nouveau rôle -----------------------------------------------------------


@pytest.mark.parametrize(
    ("before", "after", "saved"),
    [
        ("bureau", "technicien", SAVED),
        ("direction", "technicien", SAVED),
        ("direction", "bureau", SAVED_AND_CLOSED),
    ],
)
def test_the_direction_reads_the_groups_as_soon_as_the_role_is_saved(
    direction, bureau, technicien, person, login_client, before, after, saved
):
    person.role = before
    person.save(update_fields=["role"])
    office = factories.chat_group(direction, bureau, person, name="Bureau et Direction")
    team = factories.chat_group(person, technicien, name="Équipe du matin")
    factories.chat_group(direction, technicien, name="Sans cette personne")
    response = _save(login_client(direction), person, after)
    assert response.redirect_chain == [(_listing(person), 302)]
    page = _text(response)
    assert saved + WARNING in page
    assert "2 groupes de discussion" in page
    for group in (office, team):
        assert group.name in page
        assert f'action="{_take_out(group, person)}"' in page
        assert f"Retirer Camille Rey du groupe « {group.name} » ?" in page.replace("\xa0", " ")
    assert "Sans cette personne" not in page
    # Rien n'est retiré à la place de la Direction : elle choisit.
    assert Membership.objects.filter(user=person).count() == 2


@pytest.mark.parametrize(
    ("before", "after", "saved"),
    [
        ("technicien", "bureau", SAVED_AND_CLOSED),
        ("bureau", "direction", SAVED_AND_CLOSED),
        ("technicien", "technicien", SAVED),
    ],
)
def test_a_role_that_loses_nothing_says_nothing(
    direction, person, login_client, before, after, saved
):
    person.role = before
    person.save(update_fields=["role"])
    factories.chat_group(direction, person, name="Bureau et Direction")
    response = _save(login_client(direction), person, after, first_name="Camille-Anne")
    assert response.redirect_chain == [(f"/comptes/{person.pk}/", 302)]
    page = _text(response)
    assert saved.strip() in page
    assert "reste membre" not in page


def test_without_any_group_the_page_of_the_account_comes_back(direction, person, login_client):
    response = _save(login_client(direction), person, "technicien")
    assert response.redirect_chain == [(f"/comptes/{person.pk}/", 302)]
    assert "reste membre" not in _text(response)


def test_a_deactivated_account_reads_nothing_so_no_warning(direction, person, login_client):
    factories.chat_group(direction, person)
    person.is_active = False
    person.save(update_fields=["is_active"])
    response = _save(login_client(direction), person, "technicien")
    assert "reste membre" not in _text(response)


def test_what_a_role_loses():
    ranked = [Role.DIRECTION, Role.BUREAU, Role.TECHNICIEN]
    for higher, before in enumerate(ranked):
        for lower, after in enumerate(ranked):
            assert roles.loses_rights(before, after) is (lower > higher)


def test_the_registered_apps_hear_a_loss_only(person):
    heard = []
    with roles.use(heard.append):
        assert roles.changed(person, Role.TECHNICIEN) is False
        assert heard == []
        assert roles.changed(person, Role.DIRECTION) is True
        assert heard == [person]


# « Retirer », groupe par groupe -----------------------------------------------------------------


def test_removing_takes_the_account_out_and_comes_back_to_the_list(
    direction, bureau, technicien, person, login_client
):
    office = factories.chat_group(bureau, person, name="Bureau et Direction")
    team = factories.chat_group(bureau, technicien, person, name="Équipe du matin")
    person.role = "technicien"
    person.save(update_fields=["role"])
    reader = login_client(person)
    conversation = reverse("chat:conversation", args=[office.pk])
    assert reader.get(conversation).status_code == 200
    client = login_client(direction)
    response = client.post(_take_out(office, person), follow=True)
    assert response.redirect_chain == [(_listing(person), 302)]
    page = _text(response)
    assert "Camille Rey ne fait plus partie du groupe « Bureau et Direction »." in page
    assert _take_out(office, person) not in page
    assert _take_out(team, person) in page  # l'autre groupe attend toujours sa réponse
    assert "1 groupe de discussion" in page
    assert reader.get(conversation).status_code == 403
    # La conversation et le journal gardent la trace, comme pour tout retrait (FR-002).
    line = Message.objects.get(group=office, event="removed")
    assert (line.author, line.subject) == (direction, person)
    entry = AuditEntry.objects.get(action="chat.member_remove")
    assert (entry.actor, entry.object_id) == (direction, str(office.pk))
    assert entry.new_value == str(person.pk)


def test_an_archived_group_is_listed_and_can_be_left_too(direction, bureau, person, login_client):
    """Ses anciens messages se lisent encore (FR-004) : le retrait vaut aussi pour lui."""
    old = factories.chat_group(bureau, person, name="Projet terminé")
    _archived(old, direction)
    client = login_client(direction)
    page = _text(client.get(_listing(person)))
    assert "Projet terminé" in page and "Archivé" in page
    page = _text(client.post(_take_out(old, person), follow=True))
    assert "Camille Rey ne fait plus partie du groupe « Projet terminé »." in page
    assert not Membership.objects.filter(user=person).exists()
    old.refresh_from_db()
    assert not old.is_active
    # La page des membres d'un groupe archivé ne change toujours rien (FR-004).
    response = client.post(
        reverse("chat:members", args=[old.pk]), {"action": "remove", "user": bureau.pk}
    )
    assert response.status_code == 409


def test_a_second_click_says_it_is_already_done(direction, bureau, person, login_client):
    group = factories.chat_group(bureau, person)
    client = login_client(direction)
    client.post(_take_out(group, person))
    response = client.post(_take_out(group, person), follow=True)
    assert response.redirect_chain == [(_listing(person), 302)]
    assert "Cette personne n'est plus membre du groupe." in _text(response)


@pytest.mark.parametrize("who", ["bureau", "technicien", "person"])
def test_only_the_direction_removes_from_the_list(
    request, direction, bureau, technicien, technicien_b, person, login_client, who
):
    """Le bureau du groupe garde sa page des membres (FR-002) ; cette adresse-ci, qui vaut aussi
    pour un groupe archivé, est à la Direction."""
    group = factories.chat_group(bureau, technicien, technicien_b, person)
    client = login_client(request.getfixturevalue(who))
    for member in (technicien_b, person):
        assert client.post(_take_out(group, member)).status_code == 403
    assert Membership.objects.filter(group=group).count() == 4


def test_the_address_refuses_a_reading_and_what_it_does_not_know(
    direction, bureau, person, login_client
):
    group = factories.chat_group(bureau, person)
    outside = factories.subcontractor(factories.company(direction))
    factories.chat_member(group, outside)
    client = login_client(direction)
    assert client.get(_take_out(group, person)).status_code == 405
    assert client.post(reverse("chat:take_out", args=[999_999, person.pk])).status_code == 404
    assert client.post(reverse("chat:take_out", args=[group.pk, 999_999])).status_code == 404
    # Un sous-traitant quitte un groupe par les étapes de ses chantiers (018, FR-028).
    assert client.post(_take_out(group, outside)).status_code == 404
    assert Membership.objects.filter(group=group).count() == 3


# Dans « Encore à son nom » ----------------------------------------------------------------------


def _groups_of(account):
    return next((group for group in open_work.of(account) if group.reads), None)


def _lines(group) -> list[tuple[str, str]]:
    """Le nom et le détail de chaque groupe, espaces insécables ramenées à une espace."""
    return [(item.text, item.detail.replace("\xa0", " ")) for item in group.items]


def test_the_list_says_who_is_in_each_group(
    direction, bureau, technicien, technicien_b, make_user, person
):
    """Les membres disent si le groupe concerne encore la personne. Ceux dont tous les autres
    membres ont le droit qu'elle n'a plus viennent d'abord, les archivés à la fin."""
    person.role = "technicien"
    person.save(update_fields=["role"])
    gone = make_user("parti.test", role="technicien", first_name="Ugo", last_name="Parti")
    gone.is_active = False
    gone.save(update_fields=["is_active"])
    factories.chat_group(bureau, technicien, technicien_b, person, name="Chantier")
    factories.chat_group(direction, bureau, person, gone, name="Tarifs")
    factories.chat_group(direction, person, name="Zone")
    factories.chat_group(person, name="Pense-bête")
    old = factories.chat_group(bureau, technicien, person, name="Ancien")
    _archived(old, direction)
    group = _groups_of(person)
    assert (group.count, group.label) == (5, "groupes de discussion")
    assert _lines(group) == [
        ("Tarifs", "Avec Basile B. et Dana D., tous du bureau"),
        ("Zone", "Avec Dana D., de la direction"),
        ("Chantier", "Avec Basile B., Lou L. et Tom T."),
        ("Pense-bête", "Seul membre"),
        ("Ancien", "Archivé, avec Basile B. et Tom T."),
    ]
    assert group.items[0].url.startswith("/discussions/")
    person.role = "bureau"
    person.save(update_fields=["role"])
    assert _lines(_groups_of(person))[:2] == [
        ("Zone", "Avec Dana D., de la direction"),
        ("Chantier", "Avec Basile B., Lou L. et Tom T."),
    ]


def test_a_departure_shows_the_groups_as_well(direction, bureau, person, login_client):
    factories.chat_group(bureau, person, name="Bureau et Direction")
    client = login_client(direction)
    page = _text(client.get(f"/comptes/{person.pk}/"))
    box = page[page.index("Désactiver le compte ?") :]
    assert "Encore à son nom" in box
    assert "<strong>1</strong> groupe de discussion" in box
    assert "Tant que ce compte est actif, il lit tous ses messages." in box
    page = _text(client.post(f"/comptes/{person.pk}/desactiver/", follow=True))
    assert "Encore à son nom" in page
    assert "Réactivé, ce compte lirait de nouveau ses messages." in page


def test_the_page_of_an_active_account_says_how_many_groups_it_reads(
    direction, bureau, person, login_client
):
    client = login_client(direction)
    row = "<dt>Groupes de discussion</dt>"
    assert row not in _text(client.get(f"/comptes/{person.pk}/"))
    factories.chat_group(bureau, person)
    page = _text(client.get(f"/comptes/{person.pk}/"))
    assert f'{row}<dd><a href="{_listing(person)}">1 groupe</a></dd>' in page
    factories.chat_group(bureau, person)
    assert ">2 groupes</a>" in _text(client.get(f"/comptes/{person.pk}/"))


def test_the_groups_of_an_active_account_come_first_in_its_list(
    direction, bureau, technicien, login_client
):
    """Un compte actif les lit encore ; pour un départ, ce qui attend sur le terrain passe avant."""
    factories.planned(direction, [technicien], timezone.localdate())
    factories.chat_group(bureau, technicien)
    client = login_client(direction)
    page = client.get(_listing(technicien)).content.decode()
    assert page.index('id="groupes"') < page.index('id="interventions"')
    technicien.is_active = False
    technicien.save(update_fields=["is_active"])
    page = client.get(_listing(technicien)).content.decode()
    assert page.index('id="interventions"') < page.index('id="groupes"')
