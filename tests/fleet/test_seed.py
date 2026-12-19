"""Véhicules et lieux du jour fictifs (lot F12, spec 019, T029, FR-036) : refusés sur des données
réelles, jamais en double, les trois états des échéances et les lieux du jour de la carte (dont
un en France voisine et une étape de chantier)."""

import io
from datetime import UTC, datetime

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.fleet import deadlines, places
from apps.fleet.models import Stage, Vehicle

pytestmark = pytest.mark.django_db


def _run(*args) -> str:
    out = io.StringIO()
    call_command(*args, stdout=out, stderr=io.StringIO())
    return out.getvalue()


def test_seed_is_refused_on_real_data(monkeypatch, make_user):
    monkeypatch.setenv("FILDEAU_DATA_PROTECTED", "1")
    make_user("bureau.demo", "bureau")
    with pytest.raises(CommandError, match="Refusé"):
        call_command("seed_demo_fleet")
    assert not Vehicle.objects.exists()


def test_seed_needs_the_demo_accounts(monkeypatch):
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    with pytest.raises(CommandError, match="seed_demo"):
        call_command("seed_demo_fleet")


def test_seed_loads_vehicles_and_the_places_of_the_day_once(monkeypatch):
    # Un lundi : le planning ne montre une étape de chantier qu'un jour ouvré (D-271).
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)
    monkeypatch.setenv("FILDEAU_DEMO_PASSWORD", "Demo-Fictif-2026!")
    _run("seed_demo")
    first = _run("seed_demo_fleet")
    assert "3 véhicule(s) ajouté(s), 3 intervention(s) et 1 étape(s)" in first
    assert "0 véhicule(s) ajouté(s), 0 intervention(s) et 0 étape(s)" in _run("seed_demo_fleet")

    today = timezone.localdate()
    vehicles = list(Vehicle.objects.in_fleet().order_by("plate"))
    assert [vehicle.plate for vehicle in vehicles] == ["GE 000001", "GE 000002", "GE 000003"]
    assert "Fourgon 1" not in {vehicle.name for vehicle in vehicles}
    stages = [deadlines.state(vehicle, today).stage for vehicle in vehicles]
    assert stages == [Stage.SOON, Stage.OVERDUE, "ok"]
    assert [vehicle.driver.username if vehicle.driver else "" for vehicle in vehicles] == [
        "technicien.demo",
        "technicien2.demo",
        "",
    ]
    assert AuditEntry.objects.filter(action="fleet.vehicle.create").exists()
    assert not any(vehicle.tracker_id for vehicle in vehicles)

    found = places.today(today)
    assert len(found) == 4
    assert sum(place.is_step for place in found) == 1
    assert any(place.address.endswith("74100 Annemasse") for place in found)
    assert all(place.workers for place in found)
