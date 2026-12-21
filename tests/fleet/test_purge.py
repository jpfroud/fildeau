"""Effacement de la nuit de la rubrique « Géolocalisation » (lot F12, spec 019, T043 ; FR-027,
FR-034, revue D2) : positions de plus de 30 jours, adresses converties sans usage depuis 13 mois,
une ligne avec leurs nombres (rien quand les deux sont nuls). Données fictives seulement."""

import io
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from django.apps import apps
from django.core.management import call_command
from django.utils import timezone

from apps.fleet import geocoding, tracking
from apps.fleet.models import Country, GeocodedAddress, Outcome, Position, Vehicle

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 2, 0, tzinfo=UTC))


def _position(vehicle, day: date) -> Position:
    moment = datetime(day.year, day.month, day.day, 9, 0, tzinfo=UTC)
    return Position.objects.create(
        vehicle=vehicle, day=day, measured_at=moment, received_at=moment,
        latitude=Decimal("46.2"), longitude=Decimal("6.14"),
    )  # fmt: skip


def _address(key: str, last_used: date) -> GeocodedAddress:
    return GeocodedAddress.objects.create(
        key=key, country=Country.SWITZERLAND, outcome=Outcome.NOT_FOUND, last_used=last_used
    )


@pytest.mark.parametrize(
    ("day", "months", "expected"),
    [
        (date(2026, 12, 14), 13, date(2025, 11, 14)),
        (date(2027, 3, 31), 13, date(2026, 2, 28)),
        (date(2028, 3, 30), 1, date(2028, 2, 29)),
        (date(2026, 1, 5), 13, date(2024, 12, 5)),
    ],
)
def test_months_before(day, months, expected):
    assert geocoding.months_before(day, months) == expected


def test_positions_of_more_than_30_days_are_purged():
    van = Vehicle.objects.create(name="Fourgon 1", plate="GE 1")
    _position(van, date(2026, 11, 13))  # 31 jours
    kept = _position(van, date(2026, 11, 14))  # 30 jours
    _position(van, TODAY)
    assert tracking.purge(TODAY) == 1
    assert set(Position.objects.values_list("day", flat=True)) == {kept.day, TODAY}


def test_addresses_unused_for_13_months_are_purged():
    _address("rue ancienne 1 1204 geneve", date(2025, 11, 13))
    _address("rue gardee 2 1204 geneve", date(2025, 11, 14))
    _address("rue du jour 3 1204 geneve", TODAY)
    assert geocoding.purge(TODAY) == 1
    assert GeocodedAddress.objects.count() == 2


def test_the_nightly_hook_says_both_numbers_in_one_line():
    hook = apps.get_app_config("fleet").purge_expired
    assert hook() == ""  # rien à effacer : aucune ligne
    van = Vehicle.objects.create(name="Fourgon 1", plate="GE 1")
    _position(van, date(2026, 10, 1))
    _position(Vehicle.objects.create(name="Fourgon 2", plate="GE 2"), date(2026, 10, 2))
    _address("rue ancienne 1 1204 geneve", date(2024, 1, 1))
    assert hook() == "Géolocalisation : 2 position(s) et 1 adresse(s) convertie(s) effacée(s)."


def test_the_nightly_purge_ends_well_without_any_position():
    """Cas sans positions (réception jamais activée) : l'effacement de la nuit finit bien, sans
    ligne de la rubrique ; « fildeau purge » note alors l'heure et le motif « effacement » de la
    surveillance reste muet (tests/ops/test_purge.py)."""
    out = io.StringIO()
    call_command("purge_expired", stdout=out, stderr=io.StringIO())
    assert not Position.objects.exists()
    assert "Géolocalisation" not in out.getvalue()


def test_the_purge_command_runs_the_hook():
    van = Vehicle.objects.create(name="Fourgon 1", plate="GE 1")
    _position(van, date(2026, 10, 1))
    out = io.StringIO()
    call_command("purge_expired", stdout=out, stderr=io.StringIO())
    line = "Géolocalisation : 1 position(s) et 0 adresse(s) convertie(s) effacée(s)."
    assert line in out.getvalue()
