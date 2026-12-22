"""Réglage de la réception des positions (lot F12, spec 019, US4, T040 ; FR-024, D-311) : deux
clés, le secret du fournisseur (« posé » ou « absent », jamais montré) et l'activation par la
Direction, qui exige la date de l'information écrite des employés et le règlement ; coupure à
effet immédiat ; journal. Un lundi ; secret d'essai fictif ; données fictives seulement."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.fleet import services
from apps.fleet.models import FleetSettings, Position, Vehicle

pytestmark = pytest.mark.django_db

BEARER = "b" * 40  # secret d'essai fictif
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)  # lundi, 10 h à Genève
ACTIVATE = {"informed_on": "2026-12-01", "rules_confirmed": "on"}


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: NOW)


@pytest.fixture
def secret(settings):
    settings.FLEET_TRACKER_SECRET = BEARER


def _page(client) -> str:
    response = client.get(reverse("fleet:reception"))
    assert response.status_code == 200
    return response.content.decode()


def test_without_the_secret_the_page_says_absent_and_offers_no_activation(login_client, direction):
    """A-G19 (D-394) : l'état et l'action en mots simples, sans « secret » ni « runbook »."""
    page = _page(login_client(direction))
    assert "<dt>Fournisseur des traceurs</dt><dd>pas encore branché</dd>" in page
    assert "Réception coupée" in page
    assert 'action="/geolocalisation/positions/activer/"' not in page
    # V-G15 (D-439) : la phrase décidée, sur la page même, sans mot d'informaticien.
    assert f'<p class="reception-blocked">{escape(services.UNARMED)}</p>' in page
    assert "Pas encore activable" not in page and "code du fournisseur" not in page
    assert "runbook" not in page and "Les deux clés" not in page


def test_with_the_secret_the_page_says_set_but_never_shows_it(login_client, direction, secret):
    page = _page(login_client(direction))
    assert "<dd>branché</dd>" in page and BEARER not in page
    assert 'action="/geolocalisation/positions/activer/"' in page
    assert "Réception coupée" in page


def test_activation_is_refused_without_the_secret(login_client, direction):
    response = login_client(direction).post(reverse("fleet:reception_on"), ACTIVATE)
    assert response.status_code == 200
    # V-G15 (D-439) : la Direction lit quoi faire, sans « secret » ni « runbook ».
    error = '<div class="errors" role="alert"><p>Positions des véhicules : pas encore en service.'
    page = response.content.decode()
    assert error in page and "runbook" not in page and "secret" not in page.split("<main")[-1]
    assert not FleetSettings.load().reception_on
    assert not AuditEntry.objects.filter(action="fleet.reception.on").exists()


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"rules_confirmed": "on"}, "Indiquez la date de l&#x27;information"),
        ({"informed_on": "2026-12-01"}, "Confirmez que le règlement d&#x27;utilisation"),
        ({"informed_on": "2026-12-15", "rules_confirmed": "on"}, "ne peut pas être à venir"),
    ],
)
def test_activation_needs_the_information_date_and_the_rules(
    login_client, direction, secret, data, message
):
    response = login_client(direction).post(reverse("fleet:reception_on"), data)
    assert response.status_code == 200
    assert message in response.content.decode()
    assert not FleetSettings.load().reception_on


def test_activation_then_cut_with_who_and_when_in_the_journal(login_client, direction, secret):
    client = login_client(direction)
    response = client.post(reverse("fleet:reception_on"), ACTIVATE, follow=True)
    current = FleetSettings.objects.get()
    assert (current.reception_on, current.informed_on, current.rules_confirmed) == (
        True,
        date(2026, 12, 1),
        True,
    )
    assert (current.changed_by, current.changed_at) == (direction, NOW)
    page = response.content.decode()
    assert "Réception des positions activée." in page and "Réception activée" in page
    assert "activée le 14.12.2026 à 10:00 par Dana Direction" in page
    entry = AuditEntry.objects.get(action="fleet.reception.on")
    assert (entry.field, entry.new_value, entry.actor) == (
        "Information écrite des employés",
        "01.12.2026",
        direction,
    )

    response = client.post(reverse("fleet:reception_off"), follow=True)
    current.refresh_from_db()
    assert not current.reception_on and current.informed_on == date(2026, 12, 1)
    assert "les envois des traceurs sont refusés" in response.content.decode()
    assert AuditEntry.objects.filter(action="fleet.reception.off", actor=direction).count() == 1
    # Effet immédiat : l'envoi suivant d'un traceur est refusé.
    Vehicle.objects.create(name="Fourgon 1", plate="GE 1", tracker_id="traceur-1")
    sent = client.post(
        reverse("fleet:tracker"),
        f"id=traceur-1&lat=46.2&lon=6.14&timestamp={int(NOW.timestamp())}",
        content_type="application/x-www-form-urlencoded",
        HTTP_AUTHORIZATION=f"Bearer {BEARER}",
    )
    assert sent.status_code == 404 and not Position.objects.exists()


def test_cutting_a_reception_already_cut_writes_nothing(login_client, direction):
    login_client(direction).post(reverse("fleet:reception_off"))
    assert not AuditEntry.objects.filter(action="fleet.reception.off").exists()
    assert not FleetSettings.load().reception_on


def test_the_page_shows_the_last_position_received(login_client, direction, secret):
    van = Vehicle.objects.create(name="Fourgon 1", plate="GE 1", tracker_id="traceur-1")
    Position.objects.create(
        vehicle=van, day=date(2026, 12, 14), measured_at=NOW, received_at=NOW,
        latitude=Decimal("46.2"), longitude=Decimal("6.14"),
    )  # fmt: skip
    assert "Fourgon 1 (GE 1), le 14.12.2026 à 10:00" in _page(login_client(direction))


def test_only_the_direction_has_the_link_from_the_vehicles(login_client, direction, bureau):
    link = f'href="{reverse("fleet:reception")}"'
    assert link in login_client(direction).get(reverse("fleet:vehicles")).content.decode()
    assert link not in login_client(bureau).get(reverse("fleet:vehicles")).content.decode()
