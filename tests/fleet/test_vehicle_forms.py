"""Formulaire d'un véhicule (lot F12, spec 019, US2, FR-013, FR-014 ; data-model.md, Vehicle).
Données fictives seulement."""

from datetime import date

import pytest
from django.utils import timezone

from apps.fleet.forms import PLATE_FORMAT, PLATE_TAKEN, TRACKER_TAKEN, VehicleForm, normalize_plate
from apps.fleet.models import Vehicle

pytestmark = pytest.mark.django_db


def _data(**changes) -> dict:
    return {"name": "Fourgon 1", "plate": "GE 123456", "driver": ""} | changes


@pytest.mark.parametrize(
    ("typed", "plate"),
    [
        ("GE 123456", "GE 123456"),
        ("ge123456", "GE 123456"),
        (" vd-12.345 ", "VD 12345"),
        ("ZH 1", "ZH 1"),
        ("GE 000001", "GE 000001"),
    ],
)
def test_a_plate_is_saved_in_capitals_with_one_space(typed, plate):
    assert normalize_plate(typed) == plate
    form = VehicleForm(_data(plate=typed))
    assert form.is_valid(), form.errors
    assert form.cleaned_data["plate"] == plate


@pytest.mark.parametrize("typed", ["GE", "123456", "GE 1234567", "G 12", "GE 12A", "GE12 34X"])
def test_a_plate_must_have_the_swiss_form(typed):
    form = VehicleForm(_data(plate=typed))
    assert not form.is_valid()
    assert form.errors["plate"] == [PLATE_FORMAT]


def test_a_plate_needs_a_canton_code():
    form = VehicleForm(_data(plate="XX 123"))
    assert not form.is_valid()
    assert form.errors["plate"] == ["« XX » n'est pas le code d'un canton suisse."]


def test_name_and_plate_are_required_and_the_name_is_squeezed():
    form = VehicleForm(_data(name="   ", plate=""))
    assert not form.is_valid()
    assert form.errors["name"] == ["Indiquez le nom du véhicule."]
    assert form.errors["plate"] == ["Indiquez la plaque."]
    form = VehicleForm(_data(name="  Fourgon   2 "))
    assert form.is_valid(), form.errors
    assert form.cleaned_data["name"] == "Fourgon 2"
    form = VehicleForm(_data(name="x" * 61))
    assert form.errors["name"] == ["Le nom fait 60 caractères au plus."]


def test_a_plate_is_unique_in_the_fleet_but_a_retired_one_can_be_taken():
    kept = Vehicle.objects.create(name="Fourgon 1", plate="GE 123456")
    form = VehicleForm(_data(plate="ge 123456"))
    assert not form.is_valid()
    assert form.errors["plate"] == [PLATE_TAKEN]
    edit = VehicleForm(_data(plate="GE 123456"), vehicle=kept)  # le véhicule lui-même
    assert edit.is_valid(), edit.errors
    kept.retired_at = timezone.now()
    kept.save()
    assert VehicleForm(_data(plate="GE 123456")).is_valid()


def test_a_retired_vehicle_is_compared_to_nobody():
    Vehicle.objects.create(name="Fourgon 2", plate="GE 7")
    retired = Vehicle.objects.create(name="Fourgon 1", plate="GE 7", retired_at=timezone.now())
    assert VehicleForm(_data(plate="GE 7"), vehicle=retired).is_valid()


def test_the_driver_is_an_active_account_in_alphabetical_order(direction, bureau, technicien):
    technicien.is_active = False
    technicien.save()
    form = VehicleForm(_data())
    names = [label for value, label in form.fields["driver"].choices]
    assert names == ["Aucun", "Basile Bureau", "Dana Direction"]
    refused = VehicleForm(_data(driver=str(technicien.pk)))
    assert not refused.is_valid()
    assert refused.errors["driver"] == ["Choisissez un compte actif."]


def test_a_deactivated_driver_stays_offered_to_his_vehicle(bureau, technicien):
    vehicle = Vehicle.objects.create(name="Fourgon 1", plate="GE 1", driver=technicien)
    technicien.is_active = False
    technicien.save()
    form = VehicleForm(_data(driver=str(technicien.pk), plate="GE 1"), vehicle=vehicle)
    assert "Tom Terrain (compte désactivé)" in [label for _, label in form.fields["driver"].choices]
    assert form.is_valid(), form.errors
    assert form.cleaned_data["driver"] == technicien


def test_deadlines_are_optional_dates():
    form = VehicleForm(_data(service_due="2027-01-08", inspection_due=""))
    assert form.is_valid(), form.errors
    assert (form.cleaned_data["service_due"], form.cleaned_data["inspection_due"]) == (
        date(2027, 1, 8),
        None,
    )
    form = VehicleForm(_data(service_due="31.02.2027"))
    assert form.errors["service_due"] == ["Indiquez une date valide."]


def test_the_tracker_field_exists_for_the_direction_only():
    assert "tracker_id" not in VehicleForm(_data())
    sent = VehicleForm(_data(tracker_id="traceur-1"))  # envoyé par le Bureau : ignoré
    assert sent.is_valid(), sent.errors
    assert "tracker_id" not in sent.cleaned_data
    form = VehicleForm(_data(tracker_id=" traceur-1 "), direction=True)
    assert form.is_valid(), form.errors
    assert form.cleaned_data["tracker_id"] == "traceur-1"


@pytest.mark.parametrize("typed", ["traceur 1", "trâceur", "<b>", "a" * 65])
def test_a_tracker_id_keeps_to_letters_digits_and_four_signs(typed):
    form = VehicleForm(_data(tracker_id=typed), direction=True)
    assert not form.is_valid()
    assert "tracker_id" in form.errors


def test_a_tracker_id_is_unique_in_the_fleet():
    Vehicle.objects.create(name="Fourgon 2", plate="GE 2", tracker_id="traceur-1")
    form = VehicleForm(_data(tracker_id="traceur-1"), direction=True)
    assert not form.is_valid()
    assert form.errors["tracker_id"] == [TRACKER_TAKEN]
    Vehicle.objects.update(retired_at=timezone.now())
    assert VehicleForm(_data(tracker_id="traceur-1"), direction=True).is_valid()
    assert VehicleForm(_data(tracker_id=""), direction=True).is_valid()
