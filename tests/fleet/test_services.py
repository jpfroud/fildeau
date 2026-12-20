"""Gestes sur les véhicules (lot F12, spec 019, US2, FR-013 à FR-018). Données fictives."""

from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.core.models import AuditEntry
from apps.fleet import services
from apps.fleet.forms import PLATE_TAKEN, TRACKER_TAKEN
from apps.fleet.models import Vehicle

pytestmark = pytest.mark.django_db


def _journal(vehicle, action=None):
    entries = AuditEntry.objects.filter(object_type="vehicle", object_id=str(vehicle.pk))
    if action:
        entries = entries.filter(action=action)
    return [
        (entry.action, entry.field, entry.old_value, entry.new_value, entry.actor_id)
        for entry in entries.order_by("pk")
    ]


def _fourgon(**changes) -> dict:
    return {
        "name": "Fourgon 1",
        "plate": "GE 123456",
        "driver": None,
        "service_due": None,
        "inspection_due": None,
    } | changes


def test_create_journals_each_entered_field(bureau, technicien):
    vehicle = services.create(
        _fourgon(driver=technicien, inspection_due=date(2027, 1, 8)), actor=bureau
    )
    assert Vehicle.objects.in_fleet().get() == vehicle
    assert vehicle.tracker_id == ""
    assert _journal(vehicle) == [
        ("fleet.vehicle.create", "Nom", "", "Fourgon 1", bureau.pk),
        ("fleet.vehicle.create", "Plaque", "", "GE 123456", bureau.pk),
        ("fleet.vehicle.create", "Conducteur habituel", "", "Tom Terrain", bureau.pk),
        ("fleet.vehicle.create", "Prochaine expertise", "", "08.01.2027", bureau.pk),
    ]


def test_update_journals_the_changed_fields_before_and_after(bureau, direction, technicien):
    vehicle = services.create(_fourgon(inspection_due=date(2027, 1, 8)), actor=bureau)
    data = _fourgon(inspection_due=date(2028, 1, 8), driver=technicien, name="Fourgon 1")
    vehicle, changed = services.update(vehicle.pk, data, actor=direction)
    assert changed == ["driver", "inspection_due"]
    assert (vehicle.inspection_due, vehicle.driver) == (date(2028, 1, 8), technicien)
    assert _journal(vehicle, "fleet.vehicle.update") == [
        ("fleet.vehicle.update", "Conducteur habituel", "", "Tom Terrain", direction.pk),
        ("fleet.vehicle.update", "Prochaine expertise", "08.01.2027", "08.01.2028", direction.pk),
    ]
    assert services.update(vehicle.pk, data, actor=direction)[1] == []  # rien de changé
    assert len(_journal(vehicle, "fleet.vehicle.update")) == 2


def test_the_tracker_changes_only_when_it_is_sent(bureau, direction):
    vehicle = services.create(_fourgon(tracker_id="traceur-1"), actor=direction)
    services.update(vehicle.pk, _fourgon(name="Fourgon 9"), actor=bureau)  # formulaire du Bureau
    vehicle.refresh_from_db()
    assert (vehicle.name, vehicle.tracker_id) == ("Fourgon 9", "traceur-1")
    services.update(vehicle.pk, _fourgon(tracker_id=""), actor=direction)
    vehicle.refresh_from_db()
    assert vehicle.tracker_id == ""
    assert _journal(vehicle, "fleet.vehicle.update")[-1] == (
        "fleet.vehicle.update", "Identifiant du traceur", "traceur-1", "", direction.pk,
    )  # fmt: skip


def test_update_locks_the_vehicle_row_alone(bureau):
    vehicle = services.create(_fourgon(), actor=bureau)
    with CaptureQueriesContext(connection) as queries:
        services.update(vehicle.pk, _fourgon(name="Fourgon 2"), actor=bureau)
    locks = [query["sql"] for query in queries if "FOR UPDATE" in query["sql"]]
    assert len(locks) == 1 and 'FOR UPDATE OF "fleet_vehicle"' in locks[0]


def test_a_plate_or_tracker_taken_at_the_same_time_is_a_field_message(bureau, direction):
    services.create(_fourgon(tracker_id="traceur-1"), actor=direction)
    with pytest.raises(ValidationError) as plate:
        services.create(_fourgon(name="Fourgon 2"), actor=bureau)
    assert plate.value.message_dict == {"plate": [PLATE_TAKEN]}
    with pytest.raises(ValidationError) as tracker:
        services.create(_fourgon(plate="GE 2", tracker_id="traceur-1"), actor=direction)
    assert tracker.value.message_dict == {"tracker_id": [TRACKER_TAKEN]}
    assert Vehicle.objects.count() == 1  # la requête continue : la base reste utilisable


def test_retire_keeps_everything_and_restore_brings_it_back(bureau):
    vehicle = services.create(_fourgon(), actor=bureau)
    services.retire(vehicle.pk, actor=bureau)
    services.retire(vehicle.pk, actor=bureau)  # déjà retiré : rien de plus
    vehicle.refresh_from_db()
    assert vehicle.retired_at is not None
    assert not Vehicle.objects.in_fleet().exists()
    services.restore(vehicle.pk, actor=bureau)
    services.restore(vehicle.pk, actor=bureau)  # déjà au parc : rien de plus
    vehicle.refresh_from_db()
    assert vehicle.retired_at is None
    assert _journal(vehicle)[-2:] == [
        ("fleet.vehicle.retire", "Parc", "au parc", "retiré du parc", bureau.pk),
        ("fleet.vehicle.restore", "Parc", "retiré du parc", "au parc", bureau.pk),
    ]


def test_restore_is_refused_when_the_plate_or_tracker_was_taken(bureau, direction):
    old = services.create(_fourgon(tracker_id="traceur-1"), actor=direction)
    services.retire(old.pk, actor=bureau)
    services.create(_fourgon(name="Fourgon 2"), actor=bureau)
    with pytest.raises(ValidationError) as plate:
        services.restore(old.pk, actor=bureau)
    assert plate.value.messages == [
        "Un véhicule du parc porte déjà la plaque GE 123456 : modifiez la plaque de ce "
        "véhicule avant de le remettre au parc."
    ]
    services.update(old.pk, _fourgon(plate="GE 7"), actor=bureau)
    services.create(
        _fourgon(name="Fourgon 3", plate="GE 3", tracker_id="traceur-1"), actor=direction
    )
    with pytest.raises(ValidationError) as tracker:
        services.restore(old.pk, actor=bureau)
    assert "porte déjà ce traceur" in tracker.value.messages[0]
    old.refresh_from_db()
    assert old.retired_at is not None
