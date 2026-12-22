"""Cloche d'un compte qui quitte le Bureau ou la Direction (lot L6, D-549 ; FR-031) : les lignes
réservées à son ancien rôle s'effacent avec l'enregistrement du nouveau ; celles qui s'adressent à
la personne restent. Données fictives."""

import pytest

from apps.notifications import services
from apps.notifications.models import DIRECTION_KINDS, OFFICE_KINDS, Kind, Notification

pytestmark = pytest.mark.django_db

# Celles qui s'adressent à la personne : ses interventions, ses congés, ses heures, ses groupes,
# les étapes de chantier de ses équipes (spécification 024, aussi pour un sous-traitant).
PERSONAL_KINDS = {
    Kind.ASSIGNED,
    Kind.REMOVED,
    Kind.MOVED,
    Kind.CANCELLED,
    Kind.REOPENED,
    Kind.URGENT,
    Kind.URGENT_OFFER,
    Kind.LEAVE_DECISION,
    Kind.HOURS_ANSWER,
    Kind.HOURS_CHANGED,
    Kind.CHAT_MESSAGE,
    Kind.CHAT_ADDED,
    Kind.CREW_ADDED,
    Kind.CREW_REMOVED,
    Kind.CREW_MOVED,
    Kind.SITE_CANCELLED,
    Kind.SITE_RESTORED,
    # Rendez-vous simples (spécification 025) : à qui figure sur le rendez-vous, quel que soit
    # son rôle.
    Kind.MEETING_ADDED,
    Kind.MEETING_MOVED,
    Kind.MEETING_REMOVED,
}


@pytest.fixture
def person(make_user):
    return make_user("camille.test", role="direction", first_name="Camille", last_name="Rey")


def _one_of_each(account) -> None:
    """Une ligne non lue de chaque type dans la cloche de ce compte."""
    Notification.objects.bulk_create(
        Notification(recipient=account, kind=kind, text=f"Essai {kind}") for kind in Kind.values
    )


def _kinds(account) -> set:
    return set(Notification.objects.filter(recipient=account).values_list("kind", flat=True))


def _save(client, account, role, **extra):
    data = {"first_name": account.first_name, "last_name": account.last_name, "role": role}
    return client.post(f"/comptes/{account.pk}/", data | extra)


def test_every_kind_says_who_reads_it():
    """Un type ajouté se range ici : au bureau, à la Direction, ou à la personne elle-même."""
    assert set(Kind) == OFFICE_KINDS | DIRECTION_KINDS | PERSONAL_KINDS
    assert not OFFICE_KINDS & DIRECTION_KINDS
    assert not PERSONAL_KINDS & (OFFICE_KINDS | DIRECTION_KINDS)


@pytest.mark.parametrize(
    ("before", "after", "erased"),
    [
        ("direction", "bureau", DIRECTION_KINDS),
        ("direction", "technicien", DIRECTION_KINDS | OFFICE_KINDS),
        ("bureau", "technicien", DIRECTION_KINDS | OFFICE_KINDS),
        ("bureau", "direction", frozenset()),
        ("technicien", "bureau", frozenset()),
        ("technicien", "direction", frozenset()),
    ],
)
def test_the_lines_of_the_former_role_are_erased(
    direction, bureau, person, login_client, before, after, erased
):
    person.role = before
    person.save(update_fields=["role"])
    _one_of_each(person)
    _one_of_each(direction)
    _one_of_each(bureau)
    assert _save(login_client(direction), person, after).status_code == 302
    assert _kinds(person) == set(Kind) - erased
    assert services.unread_count(person) == len(set(Kind) - erased)
    assert _kinds(direction) == _kinds(bureau) == set(Kind)  # celles des autres ne bougent pas


def test_another_change_of_the_account_erases_nothing(direction, person, login_client):
    person.role = "bureau"
    person.save(update_fields=["role"])
    _one_of_each(person)
    _save(login_client(direction), person, "bureau", first_name="Camille-Anne")
    assert _kinds(person) == set(Kind)


def test_a_refused_change_erases_nothing(direction, person, login_client):
    _one_of_each(person)
    client = login_client(direction)
    assert _save(client, person, "patron").status_code == 200  # rôle inconnu : rien d'enregistré
    assert _kinds(person) == set(Kind)
    person.refresh_from_db()
    assert person.role == "direction"


@pytest.mark.parametrize("who", ["bureau", "technicien"])
def test_only_the_direction_changes_a_role(request, person, login_client, who):
    _one_of_each(person)
    client = login_client(request.getfixturevalue(who))
    assert _save(client, person, "technicien").status_code == 403
    assert _kinds(person) == set(Kind)
