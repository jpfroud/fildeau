"""Alertes dues des échéances des véhicules (lot F12, spec 019, FR-020, FR-021, SC-007 ; revue D4,
research.md R8) : une par seuil et par date ; date reportée : d'autres ; véhicule retiré : aucune ;
date déjà passée : seule « dépassée » ; deux passes : une alerte ; heure du contrôle notée au plus
une fois par heure ; avertissement de la Direction quand le contrôle est en retard."""

from datetime import UTC, date, datetime, timedelta

import pytest
from django.utils import timezone

from apps.fleet import deadlines
from apps.fleet.models import DeadlineNotice, FleetSettings, Vehicle

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 14)  # lundi
NOW = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)  # 9 h en Suisse


def _vehicle(name="Fourgon 1", plate="GE 1", **fields) -> Vehicle:
    return Vehicle.objects.create(name=name, plate=plate, **fields)


def _claim(today=TODAY, now=NOW):
    return deadlines.claim_due(today, now=now)


def test_soon_then_overdue_once_each():
    van = _vehicle(inspection_due=TODAY + timedelta(days=30))
    [notice] = _claim()
    assert (notice.vehicle_id, notice.deadline, notice.stage) == (van.pk, "inspection", "soon")
    assert not notice.overdue
    assert notice.facts == "Échéance proche : Fourgon 1 (GE 1), expertise le 13.01.2027"
    assert _claim() == []
    later = TODAY + timedelta(days=31)  # dépassée dès le lendemain de la date
    [overdue] = _claim(later, NOW + timedelta(days=31))
    assert overdue.overdue
    assert overdue.facts == "Échéance dépassée : Fourgon 1 (GE 1), expertise le 13.01.2027"
    assert _claim(later, NOW + timedelta(days=31)) == []
    assert DeadlineNotice.objects.count() == 2


def test_a_date_already_past_gives_only_the_overdue_notice():
    _vehicle(service_due=TODAY - timedelta(days=1))
    [notice] = _claim()
    assert notice.stage == "overdue"
    assert notice.facts == "Échéance dépassée : Fourgon 1 (GE 1), service le 13.12.2026"


def test_a_postponed_date_calls_new_notices():
    van = _vehicle(inspection_due=TODAY + timedelta(days=5))
    assert len(_claim()) == 1
    van.inspection_due = TODAY + timedelta(days=20)
    van.save()
    [again] = _claim()
    assert (again.due, again.stage) == (TODAY + timedelta(days=20), "soon")


def test_far_dates_and_retired_vehicles_give_nothing():
    _vehicle(service_due=TODAY + timedelta(days=31))
    _vehicle("Fourgon 2", "GE 2", inspection_due=TODAY, retired_at=timezone.now())
    assert _claim() == []
    assert not DeadlineNotice.objects.exists()


def test_two_passes_at_once_give_one_notice(monkeypatch):
    """La seconde passe a lu les alertes dues avant que la première ne les réserve : la
    contrainte d'unicité la départage, elle ne rend rien (revue D4)."""
    _vehicle(inspection_due=TODAY)
    stale = deadlines.pending(TODAY)
    assert len(_claim()) == 1
    monkeypatch.setattr(deadlines, "pending", lambda today: stale)
    assert _claim() == []
    assert DeadlineNotice.objects.count() == 1


def test_pending_reads_do_not_grow_with_the_vehicles(django_assert_num_queries):
    for number in range(3):
        _vehicle(f"Fourgon {number}", f"GE {number}", service_due=TODAY)
    with django_assert_num_queries(2):
        assert len(deadlines.pending(TODAY)) == 3


def test_the_check_time_is_written_at_most_once_an_hour():
    assert not FleetSettings.objects.exists()
    _claim()
    row = FleetSettings.objects.get()
    assert row.deadlines_checked_at == NOW
    assert row.reception_on is False  # le réglage créé ainsi ne règle rien d'autre
    _claim(now=NOW + timedelta(minutes=59))
    assert FleetSettings.objects.get().deadlines_checked_at == NOW
    _claim(now=NOW + timedelta(minutes=61))
    assert FleetSettings.objects.get().deadlines_checked_at == NOW + timedelta(minutes=61)


@pytest.mark.parametrize(
    ("now", "checked", "late"),
    [
        (NOW, None, True),  # lundi 9 h, jamais contrôlé
        (NOW, NOW - timedelta(hours=25), False),
        (NOW, NOW - timedelta(hours=27), True),
        (datetime(2026, 12, 14, 6, 30, tzinfo=UTC), None, False),  # lundi 7 h 30 : trop tôt
        (datetime(2026, 12, 19, 11, 0, tzinfo=UTC), None, False),  # samedi : jour fermé
    ],
    ids=["jamais", "25-heures", "27-heures", "avant-8-h", "samedi"],
)
def test_the_direction_warning_waits_for_a_working_day_from_8(now, checked, late):
    if checked is not None:
        FleetSettings.objects.create(pk=1, deadlines_checked_at=checked)
    assert deadlines.check_is_late(now) is late
