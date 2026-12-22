"""Deux personnes corrigent le même groupe (recette finale ; D-661, D-710) : la deuxième n'efface
plus le nom que la première vient d'enregistrer, et un membre ajouté des deux côtés n'arrête
personne. La règle elle-même est dans ``tests/core/test_seen.py``. Personnes fictives."""

import pytest
from django.urls import reverse

from apps.chat.models import Event, Message
from tests import factories
from tests.seen import opened, second_one_is_told

pytestmark = pytest.mark.django_db

FORM = "rename_form"


@pytest.fixture
def boss(login_client, direction):
    """La deuxième personne : la Direction, connectée de son côté."""
    return login_client(direction)


@pytest.fixture
def page(group):
    return reverse("chat:members", args=[group.pk])


def _rename(name: str) -> dict:
    return {"action": "rename", "name": name}


def _lines(group, event) -> int:
    return Message.objects.filter(group=group, event=event).count()


def test_two_people_rename_the_same_group(login_client, bureau, boss, group, page):
    """Le Bureau enregistre un nom ; la Direction en envoie un autre depuis sa page déjà ouverte :
    refusé, avec sa saisie, et la dernière version à portée."""
    refused = second_one_is_told(
        login_client(bureau),
        boss,
        page,
        change=_rename("Équipe du lundi"),
        other=_rename("Équipe du mardi"),
        label="Nom du groupe",
        form=FORM,
    )
    # Le refus se lit : la page revient sur la carte du nom, sous la liste des membres.
    assert 'action="#renommer"' in refused and 'id="renommer"' in refused
    group.refresh_from_db()
    assert group.name == "Équipe du lundi"
    assert _lines(group, Event.RENAMED) == 1


def test_a_second_press_and_an_old_page_still_pass(login_client, bureau, boss, group, page):
    """Le même nom écrit deux fois n'efface rien ; une page ouverte avant la mise à jour n'a pas
    d'empreinte et enregistre comme avant (D-071)."""
    client = login_client(bureau)
    mine, hers = opened(client, page, FORM), opened(boss, page, FORM)
    for sender, data in ((client, mine), (client, mine), (boss, hers)):
        answer = sender.post(page, data | _rename("Équipe du lundi"))
        assert answer.status_code == 302 and answer.url == f"{page}#contenu"
    assert _lines(group, Event.RENAMED) == 1
    assert boss.post(page, _rename("Équipe du mardi")).status_code == 302
    group.refresh_from_db()
    assert group.name == "Équipe du mardi"


def test_a_group_archived_meanwhile_says_so(login_client, bureau, group, page):
    """Archivé pendant qu'on écrivait le nouveau nom : la page le dit, plutôt que de revenir sans
    un mot sur une carte qui n'y est plus."""
    client = login_client(bureau)
    data = opened(client, page, FORM)
    group.name, group.archived_at = "Autre", group.created_at
    group.save(update_fields=["name", "archived_at"])
    answer = client.post(page, data | _rename("Équipe du lundi"))
    assert answer.status_code == 409
    assert "Ce groupe est archivé" in answer.content.decode()


def test_a_member_added_by_both_does_not_stop_the_others(
    login_client, bureau, boss, outsider, make_user, group, page
):
    """Les deux ajoutent la même personne : la deuxième lisait « Sélectionnez un choix valide »,
    et l'autre personne choisie n'entrait pas non plus."""
    other = make_user("technicien.d.test", role="technicien", first_name="Alix", last_name="Joint")
    client = login_client(bureau)
    assert client.post(page, {"action": "add", "members": [outsider.pk]}).status_code == 302
    answer = boss.post(page, {"action": "add", "members": [outsider.pk, other.pk]}, follow=True)
    assert "Membre ajouté." in answer.content.decode()
    names = set(group.memberships.values_list("user__username", flat=True))
    assert {outsider.username, other.username} <= names
    assert _lines(group, Event.ADDED) == 2
    # Tous déjà là : rien ne change, et la page le dit.
    answer = boss.post(page, {"action": "add", "members": [other.pk]}, follow=True)
    assert answer.status_code == 200
    assert "Cette personne fait déjà partie du groupe." in answer.content.decode()
    assert _lines(group, Event.ADDED) == 2
    # Un vrai refus reste un refus : rien de choisi, un compte inconnu.
    for members in ([], ["999999"], ["x"]):
        assert boss.post(page, {"action": "add", "members": members}).status_code == 400


def test_a_subcontractor_is_never_added_by_hand(boss, bureau, group, page):
    """Ses étapes décident (lot F11) : envoyé quand même, même déjà membre, il n'est pas ajouté."""
    person = factories.subcontractor(factories.company(bureau))
    assert boss.post(page, {"action": "add", "members": [person.pk]}).status_code == 400
    assert not group.memberships.filter(user=person).exists()
