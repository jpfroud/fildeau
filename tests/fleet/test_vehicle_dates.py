"""Échéances d'un véhicule : années plausibles (D-885), deux personnes (D-892), horodatage extrême
d'un traceur."""

from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.dates import OUT_OF_RANGE
from apps.core.seen import LATEST
from apps.fleet.models import FleetSettings, Position, Vehicle
from tests.seen import opened

pytestmark = pytest.mark.django_db


@pytest.fixture
def van():
    return Vehicle.objects.create(name="Fourgon", plate="GE 1", service_due=date(2026, 12, 1))


def test_an_implausible_due_date_is_refused(login_client, bureau, van):
    office = login_client(bureau)
    edit = reverse("fleet:vehicle_edit", args=[van.pk])
    sent = opened(office, edit) | {"service_due": "0026-05-01"}
    done = reverse("fleet:service_done", args=[van.pk])
    for page in (office.post(edit, sent), office.post(done, {"due": "9999-12-31"})):
        assert OUT_OF_RANGE in page.content.decode()


def test_the_second_person_does_not_erase_the_first_date(login_client, bureau, direction, van):
    url = reverse("fleet:service_done", args=[van.pk])
    first, second = login_client(bureau), login_client(direction)
    seen = [client.get(url).context["form"]["was"].value() for client in (first, second)]
    near, far = (timezone.localdate() + timedelta(days=days) for days in (200, 400))
    assert first.post(url, {"due": far.isoformat(), "was": seen[0]}).status_code == 302
    page = second.post(url, {"due": near.isoformat(), "was": seen[1]})
    assert page.status_code == 200 and LATEST in page.content.decode()
    van.refresh_from_db()
    assert van.service_due == far
    # Un second appui, ou une page ouverte avant la mise à jour, passe.
    assert first.post(url, {"due": far.isoformat(), "was": seen[0]}).status_code == 302
    assert first.post(url, {"due": near.isoformat()}).status_code == 302


@pytest.mark.parametrize("moment", ["9999-12-31T23:59:59Z", "0001-01-01T00:00:00Z"])
def test_an_extreme_moment_is_ignored(client, settings, van, moment):
    settings.FLEET_TRACKER_SECRET = "b" * 40
    FleetSettings.objects.create(
        pk=1, reception_on=True, informed_on=date(2026, 12, 1), rules_confirmed=True
    )
    Vehicle.objects.filter(pk=van.pk).update(tracker_id="traceur-1")
    sent = client.post(
        reverse("fleet:tracker"),
        f"id=traceur-1&lat=46.2&lon=6.1&timestamp={moment}",
        content_type="application/x-www-form-urlencoded",
        HTTP_AUTHORIZATION="Bearer " + "b" * 40,
    )
    assert sent.status_code < 500 and not Position.objects.exists()
