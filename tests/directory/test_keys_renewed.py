"""Plages de numéros et étages sous le sol (D-895, D-896).

« 1-3 » était rangé au « 13 », un autre immeuble, et « étage -1 » à l'étage 1. Les fiches déjà
enregistrées reprennent la bonne clé la nuit, ou dès qu'on saisit leur adresse. Données fictives.
"""

import pytest
from django.core.management import call_command
from django.urls import reverse

from apps.directory import normalize, search, services
from apps.directory.models import Building, Location
from tests import factories

pytestmark = pytest.mark.django_db

ADDRESS = {"street": "Rue des Essais", "postal_code": "1000", "city": "Exempleville"}


def _old(number: str) -> Building:
    """Un immeuble enregistré avec la règle d'avant : les deux numéros collés."""
    found = factories.building(number=number)
    key = normalize.joined_key(ADDRESS["street"], number, ADDRESS["postal_code"], ADDRESS["city"])
    Building.objects.filter(pk=found.pk).update(normalized_key=key)
    return found


def _typed(number, actor):
    return services.find_or_create_building(**ADDRESS, number=number, actor=actor)


@pytest.mark.parametrize(
    ("street", "number"),
    [
        ("Rue A", "12-14"),
        ("Rue A", "12/14"),
        ("Rue A", "12 - 14"),
        ("Rue A 12-14", ""),
        ("Rue A 12-14", "12-14"),
    ],
)
def test_a_range_keeps_its_two_numbers(street, number):
    assert normalize.building_key(street, number, "1000", "X") == "rue a 12 14 1000 x"


@pytest.mark.parametrize(
    ("number", "expected"), [("12 A", "12a"), ("3 bis", "3bis"), ("12-14 A", "12 14a")]
)
def test_letters_stay_with_their_number(number, expected):
    assert normalize.house_number(number) == expected


def test_a_range_is_not_the_building_of_the_joined_number(bureau):
    thirteen = factories.building(number="13")
    found, created = _typed("1-3", bureau)
    assert created and found.pk != thirteen.pk


def test_a_range_is_found_by_its_first_number_and_sorted_there():
    for number in ("13", "2", "12-14"):
        factories.building(number=number)
    assert [b.number for b in search.buildings("rue des essais", number="12")] == ["12-14"]
    assert [b.number for b in search.buildings("rue des essais 12-14")] == ["12-14"]
    assert [b.number for b in search.buildings("rue des essais")] == ["2", "12-14", "13"]


@pytest.mark.parametrize("known", ["1-3", "13"])
def test_an_old_key_is_recognised_before_the_night(bureau, known):
    """Ni doublon de « 1-3 », ni « 13 » pris pour lui, avant le premier passage de la nuit."""
    old = _old("1-3")
    found, created = _typed(known, bureau)
    assert (found.pk == old.pk, created) == ((True, False) if known == "1-3" else (False, True))


def test_the_form_settles_an_old_key_too(login_client, bureau):
    _old("1-3")
    other = factories.building(number="20")
    data = ADDRESS | {"number": "13", "managing_agency": ""}
    url = reverse("directory:building_update", args=[other.pk])
    assert login_client(bureau).post(url, data).status_code == 302


def test_the_night_renews_the_keys_and_merges_nothing(capsys):
    old, twin = _old("1-3"), _old("5-7")
    factories.building(number="5-7")  # déjà enregistré avec la nouvelle règle
    place = factories.location(floor="étage -1")
    Location.objects.filter(pk=place.pk).update(floor_key="1")
    count = Building.objects.count()
    call_command("purge_expired")
    said = capsys.readouterr().out
    assert "Répertoire : 2 clé(s) recalculée(s) ; 1 gardée(s), déjà prise(s)." in said
    assert ADDRESS["street"] not in said
    for row in (old, twin, place):
        row.refresh_from_db()
    assert old.normalized_key == "rue des essais 1 3 1000 exempleville"
    assert twin.normalized_key == "rue des essais 57 1000 exempleville"
    assert place.floor_key == "-1"
    assert Building.objects.count() == count
    Building.objects.filter(pk=twin.pk).delete()
    assert services.renew_keys() == ""


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("étage -1", "-1"),
        ("-1er étage", "-1"),
        ("niveau -2", "-2"),
        ("−1", "-1"),
        ("- 1", "-1"),
        ("étage 1", "1"),
        ("1-2", "1 2"),
    ],
)
def test_a_floor_below_the_ground_keeps_its_sign(value, expected):
    assert normalize.floor_key(value) == expected


def test_the_first_basement_is_not_the_first_floor(bureau):
    first = factories.location(floor="1")
    below, created = services.find_or_create_location(
        building=first.building, kind="logement", floor="étage -1", designation="A", actor=bureau
    )
    assert created and below.floor_label == "étage -1"


def test_an_old_floor_key_is_recognised_before_the_night(bureau):
    old = factories.location(floor="étage -1")
    Location.objects.filter(pk=old.pk).update(floor_key="1")
    place = {"building": old.building, "kind": old.kind, "designation": old.designation}
    first, created = services.find_or_create_location(**place, floor="étage 1", actor=bureau)
    assert created and first.pk != old.pk
    again, created = services.find_or_create_location(**place, floor="étage -1", actor=bureau)
    assert not created and again.pk == old.pk


def test_the_place_form_settles_an_old_floor_key_too(login_client, bureau):
    old = factories.location(floor="étage -1")
    Location.objects.filter(pk=old.pk).update(floor_key="1")
    other = Location.objects.create(
        building=old.building, kind=old.kind, floor="5", designation=old.designation
    )
    url = reverse("directory:location_update", args=[other.pk])
    data = {"floor": "étage -1", "designation": old.designation}
    response = login_client(bureau).post(url, data)
    assert "Ce lieu existe déjà" in response.content.decode()
