"""Alertes des échéances des véhicules dans la passe de la minute (lot F12, spec 019, D-312,
FR-020 à FR-022, SC-007 ; research.md R8) : jours ouvrés dès 7 h, chaque compte actif de la
Direction et personne d'autre, une fois par seuil et par date ; un échec ne change pas le code de
sortie de la commande."""

from datetime import UTC, date, datetime
from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.fleet.models import DeadlineNotice, FleetSettings, Vehicle
from apps.notifications import fleet, push, services
from apps.notifications.fleet import notify_deadlines
from apps.notifications.models import Kind, Notification

pytestmark = pytest.mark.django_db

# Lundi 14.12.2026, heure suisse (UTC+1 en hiver).
AT_SEVEN = datetime(2026, 12, 14, 6, 0, tzinfo=UTC)
BEFORE_SEVEN = datetime(2026, 12, 14, 5, 59, tzinfo=UTC)
SATURDAY_NOON = datetime(2026, 12, 19, 11, 0, tzinfo=UTC)
TEXT = "Échéance proche : Fourgon 1 (GE 123456), expertise le 13.01.2027"


@pytest.fixture
def van():
    return Vehicle.objects.create(
        name="Fourgon 1", plate="GE 123456", inspection_due=date(2027, 1, 13)
    )


def test_nothing_before_seven_nor_on_a_closed_day(van, direction):
    assert notify_deadlines(BEFORE_SEVEN) == 0
    assert notify_deadlines(SATURDAY_NOON) == 0
    assert not DeadlineNotice.objects.exists()
    assert not FleetSettings.objects.exists()
    assert not Notification.objects.exists()


def test_each_active_direction_account_gets_it_once(van, direction, bureau, technicien, make_user):
    second = make_user("dir.deux", role="direction", first_name="Dora", last_name="Deux")
    make_user("dir.ancien", role="direction", is_active=False)
    assert notify_deadlines(AT_SEVEN) == 1
    notes = list(Notification.objects.order_by("recipient_id"))
    assert {note.recipient for note in notes} == {direction, second}  # SC-007
    assert {(note.kind, note.text, note.vehicle_id) for note in notes} == {
        (Kind.VEHICLE_SOON, TEXT, van.pk)
    }
    assert notify_deadlines(AT_SEVEN) == 0
    assert Notification.objects.count() == 2
    assert DeadlineNotice.objects.count() == 1
    assert FleetSettings.objects.get().deadlines_checked_at is not None


def test_the_notice_opens_the_vehicle_page_and_tells_no_name_to_the_device(van, direction):
    notify_deadlines(AT_SEVEN)
    note = Notification.objects.get()
    assert services.link(direction, note, visible=set(), received=set()) == reverse(
        "fleet:vehicle", args=[van.pk]
    )
    assert push.push_text(note.kind, "") == "Échéance proche d'un véhicule"
    assert push.push_text(Kind.VEHICLE_OVERDUE, "") == "Échéance dépassée d'un véhicule"


def test_without_a_direction_account_nothing_is_reserved(van, bureau):
    assert notify_deadlines(AT_SEVEN) == 0
    assert not DeadlineNotice.objects.exists()


def _tick() -> list[str]:
    out = StringIO()
    call_command("notifications_tick", stdout=out)
    return out.getvalue().strip().splitlines()


def test_the_minute_pass_writes_its_own_line(push_keys, monkeypatch, van, direction):
    monkeypatch.setattr(timezone, "now", lambda: AT_SEVEN)
    assert _tick()[2] == "RESULT fleet deadlines=1 pushed=0 failed=0"
    assert _tick()[2] == "RESULT fleet deadlines=0 pushed=0 failed=0"


def test_a_failed_check_keeps_the_exit_code(push_keys, monkeypatch, direction, caplog):
    def broken(now=None):
        raise RuntimeError("Fourgon 1 introuvable")

    monkeypatch.setattr(fleet, "notify_deadlines", broken)
    lines = _tick()  # aucune CommandError : le code de sortie ne change pas (R8)
    assert lines[0] == "RESULT notifications alerts=0 pushed=0 failed=0"
    assert lines[-1] == "RESULT fleet deadlines=failed"
    assert "contrôle des échéances des véhicules en échec (RuntimeError)" in caplog.text
    assert "Fourgon 1" not in caplog.text
