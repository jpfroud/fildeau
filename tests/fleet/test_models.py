"""Contraintes en base de la rubrique « Géolocalisation » (lot F12, data-model.md) : chaque règle
est garantie par PostgreSQL, pas seulement par les formulaires."""

from datetime import date, datetime
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from apps.fleet.models import (
    DeadlineNotice,
    FleetSettings,
    GeocodedAddress,
    Position,
    Vehicle,
)

pytestmark = pytest.mark.django_db

DAY = date(2026, 12, 14)
NOON = timezone.make_aware(datetime(2026, 12, 14, 12, 0))


def _refused(make):
    with pytest.raises(IntegrityError), transaction.atomic():
        make()


def _vehicle(name="Fourgon 1", plate="GE 123456", **extra) -> Vehicle:
    return Vehicle.objects.create(name=name, plate=plate, **extra)


# Véhicules ----------------------------------------------------------------------------------


def test_a_plate_is_unique_among_the_vehicles_of_the_fleet():
    first = _vehicle()
    _refused(lambda: _vehicle(name="Fourgon 2"))
    first.retired_at = NOON
    first.save()
    _vehicle(name="Fourgon 2")  # la plaque d'un véhicule retiré peut resservir
    assert Vehicle.objects.in_fleet().count() == 1


def test_a_tracker_is_unique_among_the_vehicles_of_the_fleet_when_given():
    first = _vehicle(tracker_id="traceur-01")
    _refused(lambda: _vehicle(name="Fourgon 2", plate="GE 2", tracker_id="traceur-01"))
    _vehicle(name="Fourgon 3", plate="GE 3")
    _vehicle(name="Fourgon 4", plate="GE 4")  # plusieurs véhicules sans traceur
    first.retired_at = NOON
    first.save()
    _vehicle(name="Fourgon 5", plate="GE 5", tracker_id="traceur-01")


@pytest.mark.parametrize("plate", ["GE 1", "VD 123456", "ZH 42", "FR 7"])
def test_a_plate_is_a_canton_code_a_space_and_one_to_six_digits(plate):
    _vehicle(plate=plate)


@pytest.mark.parametrize(
    "plate", ["ge 123", "GE123", "GE  123", "XX 123", "GE 1234567", "GE 12A", "GE ", "G 123"]
)
def test_any_other_plate_form_is_refused(plate):
    _refused(lambda: _vehicle(plate=plate))


def test_a_tracker_id_takes_letters_digits_and_few_signs():
    _vehicle(tracker_id="Traceur_01.a:B-9")
    _refused(lambda: _vehicle(name="Fourgon 2", plate="GE 2", tracker_id="traceur 01"))
    _refused(lambda: _vehicle(name="Fourgon 3", plate="GE 3", tracker_id="traceur/01"))


def test_a_driver_account_cannot_be_deleted_while_a_vehicle_names_it(technicien):
    _vehicle(driver=technicien)
    with pytest.raises(ProtectedError):
        technicien.delete()


# Alertes des échéances ----------------------------------------------------------------------


def test_one_notice_per_deadline_date_and_stage():
    vehicle = _vehicle()

    def notice(due=DAY, stage="soon", deadline="inspection"):
        return DeadlineNotice.objects.create(
            vehicle=vehicle, deadline=deadline, due=due, stage=stage
        )

    notice()
    _refused(notice)
    notice(stage="overdue")
    notice(deadline="service")
    notice(due=date(2027, 1, 15))  # une date reportée : une autre alerte (FR-021)
    assert DeadlineNotice.objects.count() == 4


@pytest.mark.parametrize(("deadline", "stage"), [("pneus", "soon"), ("service", "late")])
def test_a_notice_names_a_known_deadline_and_stage(deadline, stage):
    vehicle = _vehicle()
    _refused(
        lambda: DeadlineNotice.objects.create(
            vehicle=vehicle, deadline=deadline, due=DAY, stage=stage
        )
    )


def test_a_vehicle_with_notices_is_never_deleted():
    vehicle = _vehicle()
    DeadlineNotice.objects.create(vehicle=vehicle, deadline="service", due=DAY, stage="soon")
    with pytest.raises(ProtectedError):
        vehicle.delete()


# Adresses converties ------------------------------------------------------------------------


def _address(key="rue des essais | 1 | 1000 | exempleville", **extra) -> GeocodedAddress:
    values = {"country": "CH", "outcome": "placed", "latitude": Decimal("46.2"), "longitude": 6}
    return GeocodedAddress.objects.create(key=key, **{**values, **extra})


def test_coordinates_exist_if_and_only_if_the_address_is_placed():
    _address()
    _address(key="b", outcome="not_found", latitude=None, longitude=None)
    _address(key="c", outcome="failed", latitude=None, longitude=None)
    _refused(lambda: _address(key="d", latitude=None))
    _refused(lambda: _address(key="e", outcome="not_found"))
    _refused(lambda: _address(key="f", outcome="failed", longitude=None))


def test_an_address_key_is_stored_once():
    _address()
    _refused(_address)


@pytest.mark.parametrize(("field", "value"), [("country", "DE"), ("outcome", "maybe")])
def test_an_address_has_a_known_country_and_outcome(field, value):
    _refused(lambda: _address(**{field: value}))


@pytest.mark.parametrize(("latitude", "longitude"), [(91, 6), (46, 181), (-91, 6)])
def test_placed_coordinates_stay_on_earth(latitude, longitude):
    _refused(lambda: _address(latitude=latitude, longitude=longitude))


# Positions ----------------------------------------------------------------------------------


def _position(vehicle, day=DAY, latitude=Decimal("46.2"), longitude=Decimal("6.1")) -> Position:
    return Position.objects.create(
        vehicle=vehicle, day=day, measured_at=NOON, latitude=latitude, longitude=longitude
    )


def test_one_position_per_vehicle_and_day():
    vehicle = _vehicle()
    _position(vehicle)
    _refused(lambda: _position(vehicle))
    _position(vehicle, day=date(2026, 12, 15))
    _position(_vehicle(name="Fourgon 2", plate="GE 2"))
    assert Position.objects.count() == 3


@pytest.mark.parametrize(("latitude", "longitude"), [(90.5, 6), (-90.5, 6), (46, 180.5)])
def test_a_position_stays_on_earth(latitude, longitude):
    vehicle = _vehicle()
    _refused(lambda: _position(vehicle, latitude=latitude, longitude=longitude))


# Réglage de la rubrique ---------------------------------------------------------------------


def test_the_settings_are_a_single_row():
    FleetSettings.objects.create(pk=1)
    _refused(lambda: FleetSettings.objects.create(pk=2))


def test_reception_needs_the_written_information_and_the_rules(direction):
    _refused(lambda: FleetSettings.objects.create(pk=1, reception_on=True))
    _refused(lambda: FleetSettings.objects.create(pk=1, reception_on=True, informed_on=DAY))
    _refused(lambda: FleetSettings.objects.create(pk=1, reception_on=True, rules_confirmed=True))
    FleetSettings.objects.create(
        pk=1, reception_on=True, informed_on=DAY, rules_confirmed=True, changed_by=direction
    )


def test_the_settings_are_read_without_being_created():
    settings = FleetSettings.load()
    assert (settings.pk, settings.reception_on, settings.informed_on) == (1, False, None)
    assert not FleetSettings.objects.exists()  # créé au premier geste, jamais à la lecture
