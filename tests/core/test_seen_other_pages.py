"""Deux personnes corrigent la même fiche (D-661) : un véhicule, les horaires de l'entreprise et
le coût horaire. La seconde, page ouverte avant l'enregistrement de la première, est avertie ;
la correction de la première reste. Mécanisme commun : ``apps/core/seen.py``. Données fictives."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.core.working_hours import LABELS, initial_values
from apps.fleet.forms import VehicleForm
from apps.fleet.models import Vehicle
from apps.worksites import finance
from apps.worksites.models import LabourCost
from tests.seen import second_one_is_told

pytestmark = pytest.mark.django_db


@pytest.fixture
def directions(login_client, direction, make_user):
    """Deux Directions, chacune dans son navigateur."""
    other = make_user("direction.deux", role="direction", first_name="Dora", last_name="Deux")
    return login_client(direction), login_client(other)


def test_vehicle_keeps_the_plate_just_corrected(login_client, bureau, direction):
    vehicle = Vehicle.objects.create(name="Fourgon 1", plate="GE 1")
    url = reverse("fleet:vehicle_edit", args=[vehicle.pk])
    second_one_is_told(
        login_client(bureau),
        login_client(direction),
        url,
        change={"plate": "GE 2"},
        other={"name": "Fourgon bleu"},
        label=str(VehicleForm.base_fields["plate"].label),
    )
    vehicle.refresh_from_db()
    assert (vehicle.plate, vehicle.name) == ("GE 2", "Fourgon 1")


def test_company_hours_keep_the_change_just_saved(directions):
    url = reverse("working_hours")
    usual = {"morning_start": "07:30", "morning_end": "12:00"}
    usual |= {"afternoon_start": "13:00", "afternoon_end": "17:00"}
    response = directions[0].post(url, {"days": ["0", "1", "2", "3", "4"], **usual})
    assert response.status_code == 302  # des horaires déjà réglés, comme au bureau
    second_one_is_told(
        *directions,
        url,
        change={"morning_start": "06:45"},
        other={"afternoon_end": "17:45"},
        label=LABELS["morning_start"],
    )
    assert str(initial_values()["morning_start"]).startswith("06:45")


def test_hourly_cost_keeps_the_amount_just_saved(directions, direction):
    finance.set_rate(Decimal("60.00"), actor=direction)
    url = reverse("hourly_cost:settings")
    second_one_is_told(
        *directions,
        url,
        change={"hourly_rate": "61.00"},
        other={"hourly_rate": "59.00"},
        label="Coût horaire moyen",
    )
    assert LabourCost.objects.get(pk=1).hourly_rate == Decimal("61.00")
