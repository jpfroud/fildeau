"""État des échéances d'un véhicule (lot F12, spec 019, US2, FR-015, data-model.md). Sans base :
le véhicule n'est pas enregistré."""

from datetime import date, timedelta

import pytest

from apps.fleet import deadlines
from apps.fleet.models import Vehicle

TODAY = date(2026, 12, 14)


def _vehicle(service=None, inspection=None) -> Vehicle:
    return Vehicle(
        name="Fourgon fictif", plate="GE 1", service_due=service, inspection_due=inspection
    )


def _in(days: int) -> date:
    return TODAY + timedelta(days=days)


def test_no_deadline_entered():
    found = deadlines.state(_vehicle(), TODAY)
    assert (found.stage, found.label, found.due, found.what) == (
        "none",
        "Aucune échéance saisie",
        None,
        "",
    )
    assert found.tone == "off"


@pytest.mark.parametrize(
    ("days", "label", "tone"),
    [
        (31, "À jour", "ok"),
        (30, "Échéance proche", "warn"),
        (1, "Échéance proche", "warn"),
        (0, "Échéance proche", "warn"),  # le jour même : encore proche
        (-1, "Échéance dépassée", "late"),  # dès le lendemain
        (-400, "Échéance dépassée", "late"),
    ],
)
def test_one_deadline_by_its_distance(days, label, tone):
    for found, what in (
        (deadlines.state(_vehicle(service=_in(days)), TODAY), "Service"),
        (deadlines.state(_vehicle(inspection=_in(days)), TODAY), "Expertise"),
    ):
        assert (found.label, found.tone, found.due, found.what) == (label, tone, _in(days), what)


def test_the_nearest_deadline_gives_the_state_and_its_date():
    found = deadlines.state(_vehicle(service=_in(60), inspection=_in(20)), TODAY)
    assert (found.label, found.due, found.what) == ("Échéance proche", _in(20), "Expertise")
    found = deadlines.state(_vehicle(service=_in(-2), inspection=_in(10)), TODAY)
    assert (found.label, found.due, found.what) == ("Échéance dépassée", _in(-2), "Service")
    found = deadlines.state(_vehicle(service=_in(90), inspection=_in(45)), TODAY)
    assert (found.label, found.due, found.what) == ("À jour", _in(45), "Expertise")


def test_both_deadlines_on_the_same_day_are_named_together():
    found = deadlines.state(_vehicle(service=_in(5), inspection=_in(5)), TODAY)
    assert (found.label, found.due, found.what) == (
        "Échéance proche",
        _in(5),
        "Service et expertise",
    )
