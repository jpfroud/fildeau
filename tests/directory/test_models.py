"""Répertoire : types, unicité des lieux, occupants successifs (FR-022, FR-023, US2-9, D-024)."""

import threading
import time
from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction

from apps.core.models import AuditEntry
from apps.directory import services
from apps.directory.models import (
    Building,
    Location,
    LocationKind,
    Occupancy,
    Person,
    Requester,
    RequesterKind,
)
from tests import factories

pytestmark = pytest.mark.django_db


def test_four_requester_kinds():
    assert dict(RequesterKind.choices) == {
        "regie": "Régie",
        "proprietaire": "Propriétaire",
        "particulier": "Particulier",
        "administration": "Administration publique",
    }


def test_unknown_requester_kind_is_refused_by_the_database():
    with pytest.raises(IntegrityError), transaction.atomic():
        Requester.objects.create(kind="autre", name="Inconnu")


def test_normalized_keys_are_computed_on_save():
    requester = factories.requester(name="Régie de l'Écluse SA")
    person = factories.person(name="  Élodie   Exemple ")
    assert requester.name_key == "regie de l ecluse sa"
    assert person.name_key == "elodie exemple"


def test_building_is_unique_by_normalized_address():
    factories.building(street="Avenue du Lac", number="3", postal_code="1000", city="Lausanne")
    with pytest.raises(IntegrityError), transaction.atomic():
        factories.building(street="av. du lac", number="3", postal_code="1000", city="LAUSANNE")


def test_location_is_unique_by_building_kind_floor_and_designation():
    building = factories.building()
    factories.location(building, floor="2e", designation="App. 21")
    with pytest.raises(IntegrityError), transaction.atomic():
        factories.location(building, floor="2ème étage", designation="21")


def test_same_designation_elsewhere_is_another_location():
    building = factories.building()
    factories.location(building, floor="", designation="Cave", kind=LocationKind.PARTIE_COMMUNE)
    factories.location(building, floor="", designation="Cave")
    factories.location(factories.building(street="Rue Autre"), floor="", designation="Cave")
    assert Location.objects.count() == 3


def test_logement_needs_a_floor_or_a_designation():
    building = factories.building()
    with pytest.raises(IntegrityError), transaction.atomic():
        factories.location(building, floor="", designation="")
    assert factories.location(building, floor="3", designation="").pk
    assert factories.location(building, floor="", designation="Maison").pk


def test_common_part_needs_a_place():
    with pytest.raises(IntegrityError), transaction.atomic():
        factories.location(kind=LocationKind.PARTIE_COMMUNE, floor="1", designation="")


def test_only_one_current_occupancy_per_logement():
    logement = factories.location()
    Occupancy.objects.create(
        location=logement, person=factories.person(), start_date=date(2026, 1, 1)
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        Occupancy.objects.create(
            location=logement, person=factories.person(name="Autre"), start_date=date(2026, 2, 1)
        )


def test_occupancy_cannot_end_before_it_starts():
    with pytest.raises(IntegrityError), transaction.atomic():
        Occupancy.objects.create(
            location=factories.location(),
            person=factories.person(),
            start_date=date(2026, 3, 1),
            end_date=date(2026, 2, 1),
        )


def test_new_occupant_closes_the_current_one_and_keeps_history(bureau):
    logement = factories.location()
    first, second = factories.person(name="Premier Occupant"), factories.person(name="Second")
    services.record_occupant(
        location=logement, person=first, start_date=date(2025, 1, 1), actor=bureau
    )
    services.record_occupant(
        location=logement, person=second, start_date=date(2026, 6, 1), actor=bureau
    )

    history = list(logement.occupancies.order_by("start_date"))
    assert [(o.person, o.start_date, o.end_date) for o in history] == [
        (first, date(2025, 1, 1), date(2026, 6, 1)),
        (second, date(2026, 6, 1), None),
    ]
    actions = list(AuditEntry.objects.order_by("id").values_list("action", "object_type"))
    assert ("occupancy.end", "occupancy") in actions
    assert actions.count(("occupancy.start", "occupancy")) == 2


def test_new_occupant_cannot_arrive_before_the_current_one(bureau):
    logement = factories.location()
    services.record_occupant(
        location=logement, person=factories.person(), start_date=date(2026, 6, 1), actor=bureau
    )
    with pytest.raises(ValidationError, match="date d'entrée"):
        services.record_occupant(
            location=logement,
            person=factories.person(name="Trop Tôt"),
            start_date=date(2026, 5, 1),
            actor=bureau,
        )
    assert logement.occupancies.get(end_date__isnull=True).start_date == date(2026, 6, 1)


def test_same_occupant_again_changes_nothing(bureau):
    logement, occupant = factories.location(), factories.person()
    services.record_occupant(
        location=logement, person=occupant, start_date=date(2026, 1, 1), actor=bureau
    )
    services.record_occupant(
        location=logement, person=occupant, start_date=date(2026, 9, 1), actor=bureau
    )
    assert logement.occupancies.count() == 1


def test_only_a_logement_has_occupants(bureau):
    common_part = factories.location(kind=LocationKind.PARTIE_COMMUNE, designation="Buanderie")
    with pytest.raises(ValidationError, match="logement"):
        services.record_occupant(
            location=common_part,
            person=factories.person(),
            start_date=date(2026, 1, 1),
            actor=bureau,
        )


def test_erasing_a_person_keeps_the_name_and_the_links(bureau):
    logement, occupant = (
        factories.location(),
        factories.person(email="essai@exemple.test", notes="Code 1234"),
    )
    services.record_occupant(
        location=logement, person=occupant, start_date=date(2026, 1, 1), actor=bureau
    )

    services.erase_person_details(occupant, actor=bureau)

    occupant.refresh_from_db()
    assert (occupant.name, occupant.phone, occupant.email, occupant.notes) == (
        "Camille Exemple",
        "",
        "",
        "",
    )
    assert logement.occupancies.get().person == occupant
    entry = AuditEntry.objects.get(action="person.erase")
    assert (entry.old_value, entry.new_value) == ("", "")


def test_find_or_create_building_reuses_the_same_address(bureau):
    first, created = services.find_or_create_building(
        street="Avenue du Lac", number="3", postal_code="1000", city="Lausanne", actor=bureau
    )
    again, created_again = services.find_or_create_building(
        street="av. du lac", number="3", postal_code="1000", city="LAUSANNE", actor=bureau
    )
    assert (created, created_again, again) == (True, False, first)
    assert Building.objects.count() == 1


def test_find_or_create_requester_reuses_a_single_namesake_of_the_same_kind(bureau):
    existing = factories.requester(name="Régie Fictive SA")
    found, created = services.find_or_create_requester(
        kind="regie", name="regie fictive sa", actor=bureau
    )
    assert (found, created) == (existing, False)
    other, created = services.find_or_create_requester(
        kind="proprietaire", name="Régie Fictive SA", actor=bureau
    )
    assert created and other != existing


def test_find_or_create_requester_refuses_to_guess_between_namesakes(bureau):
    factories.requester(name="Jean Exemple", kind="particulier")
    factories.requester(name="Jean Exemple", kind="particulier")
    with pytest.raises(ValidationError, match="Plusieurs"):
        services.find_or_create_requester(kind="particulier", name="Jean Exemple", actor=bureau)


def test_find_or_create_person_reuses_an_occupant_of_the_same_place(bureau):
    logement = factories.location()
    occupant = factories.person(name="Camille Exemple")
    services.record_occupant(
        location=logement, person=occupant, start_date=date(2026, 1, 1), actor=bureau
    )

    same, created = services.find_or_create_person(
        name="camille exemple", location=logement, actor=bureau
    )
    elsewhere, created_elsewhere = services.find_or_create_person(
        name="Camille Exemple", location=factories.location(designation="B"), actor=bureau
    )
    assert (same, created) == (occupant, False)
    assert created_elsewhere and elsewhere != occupant
    assert Person.objects.count() == 2


def test_details_typed_for_a_known_requester_complete_but_never_replace(bureau):
    without_phone = factories.requester(name="Régie Sans Téléphone", phone="")
    with_phone = factories.requester(name="Régie Avec Téléphone", phone="000 000 00 00")

    services.find_or_create_requester(
        kind="regie", name="Régie Sans Téléphone", phone="000 222 22 22", actor=bureau
    )
    services.find_or_create_requester(
        kind="regie", name="Régie Avec Téléphone", phone="000 333 33 33", actor=bureau
    )

    without_phone.refresh_from_db()
    with_phone.refresh_from_db()
    assert (without_phone.phone, with_phone.phone) == ("000 222 22 22", "000 000 00 00")
    entry = AuditEntry.objects.get(action="requester.update")
    assert (entry.object_id, entry.field, entry.old_value, entry.new_value) == (
        str(without_phone.pk),
        "phone",
        "",
        "",
    )


def _wait_until_a_connection_waits_for_a_lock(deadline: float = 10.0) -> None:
    """Attente active bornée (pas de pause fixe) : une connexion attend un verrou."""
    end = time.monotonic() + deadline
    with connection.cursor() as cursor:
        while time.monotonic() < end:
            cursor.execute(
                "SELECT count(*) FROM pg_stat_activity"
                " WHERE wait_event_type = 'Lock' AND datname = current_database()"
            )
            if cursor.fetchone()[0]:
                return
    pytest.fail("Le second appel n'attend pas le verrou du logement.")


@pytest.mark.django_db(transaction=True)
def test_simultaneous_calls_never_replace_the_occupant_just_recorded(bureau):
    """Deux appels en même temps pour un logement vide : le second ne remplace pas le premier."""
    logement = factories.location()
    first, second = factories.person(name="Premier Appel"), factories.person(name="Second Appel")
    inside, release = threading.Event(), threading.Event()
    errors = []

    def call(person, hold):
        try:
            with transaction.atomic():
                services.occupy_if_vacant(
                    location=logement, person=person, start_date=date(2026, 12, 1), actor=bureau
                )
                if hold:
                    inside.set()
                    release.wait(timeout=10)
        except Exception as error:  # remonté par l'assertion ci-dessous
            errors.append(error)
        finally:
            connection.close()

    holder = threading.Thread(target=call, args=(first, True))
    holder.start()
    assert inside.wait(timeout=10)
    latecomer = threading.Thread(target=call, args=(second, False))
    latecomer.start()
    _wait_until_a_connection_waits_for_a_lock()
    release.set()
    for thread in (holder, latecomer):
        thread.join(timeout=30)

    assert errors == []
    assert [occupancy.person for occupancy in logement.occupancies.all()] == [first]


@pytest.mark.parametrize(
    ("kind", "designation", "floor", "expected"),
    [
        (LocationKind.LOGEMENT, "App. 21", "2e", "App. 21, étage 2"),
        (LocationKind.LOGEMENT, "App. 21", "2ème étage", "App. 21, étage 2"),
        (LocationKind.LOGEMENT, "Appartement 4", "3", "Appartement 4, étage 3"),
        (LocationKind.LOGEMENT, "App. 3", "rez", "App. 3, rez"),
        (LocationKind.LOGEMENT, "Studio B", "-1", "Logement Studio B, étage -1"),
        (LocationKind.LOGEMENT, "", "1er", "Logement étage 1"),
        (LocationKind.PARTIE_COMMUNE, "Cave", "sous-sol", "Partie commune : Cave, sous-sol"),
        (LocationKind.PARTIE_COMMUNE, "Chaufferie", "", "Partie commune : Chaufferie"),
    ],
)
def test_the_place_is_written_the_same_everywhere(kind, designation, floor, expected):
    """Décision 31 : « App. 21, étage 2 » ; « Logement » seulement devant ce qui ne commence pas
    par « App » ; un étage en chiffres devient « étage n », un étage en lettres reste tel quel."""
    location = Location(kind=kind, designation=designation, floor=floor)
    assert location.place == expected
