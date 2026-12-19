"""Rien de ce qui est réservé au bureau n'arrive au terrain (lot F6, spec 015, FR-021, SC-004).

Une intervention a une durée comptée, un dépassement et un chronomètre qui tourne : chaque page
servie au technicien est relue (valeurs tirées au sort retirées) sans « Durée comptée »,
« facturable », « Dépassement », « À facturer » ni « CHF ». Les pages et envois du bureau lui
répondent 403. Les heures saisies de ses collègues sur l'intervention restent visibles.
"""

import html
import uuid

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions import fieldwork
from apps.interventions.models import Intervention, TimeEntry
from tests import factories, pages

pytestmark = pytest.mark.django_db

RESERVED = ("durée comptée", "facturable", "dépassement", "à facturer", "chf", "2 h 30")


@pytest.fixture
def today():
    return timezone.localdate()


@pytest.fixture
def job(bureau, technicien, technicien_b, today):
    """Intervention d'aujourd'hui à deux : 3 h 15 saisies, 2 h 30 comptées, chronomètre lancé."""
    intervention = factories.planned(bureau, [technicien, technicien_b], today)
    for worker, minutes in ((technicien, 105), (technicien_b, 90)):
        TimeEntry.objects.create(
            intervention=intervention,
            worker=worker,
            day=today,
            duration_minutes=minutes,
            entered_by=worker,
        )
    Intervention.objects.filter(pk=intervention.pk).update(counted_minutes=150)
    fieldwork.start(intervention, actor=technicien_b, token=uuid.uuid4())
    intervention.refresh_from_db()
    return intervention


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


def _field_pages(job):
    number = job.number
    return [
        reverse("home"),
        reverse("field:planning"),
        reverse("field:week"),
        reverse("field:detail", args=[number]),
        reverse("field:hours", args=[number]),
        reverse("field:hours", args=[number]) + "?terminer=1",
        reverse("field:material", args=[number]),
        reverse("field:photos", args=[number]),
        reverse("field:report", args=[number]),
        reverse("field:visit", args=[number]),
        reverse("notifications:list"),
        reverse("timesheets:mine"),
    ]


def test_no_field_page_shows_what_is_reserved_to_the_office(field, job):
    for url in _field_pages(job):
        response = field.get(url)
        assert response.status_code == 200, url
        page = html.unescape(response.content.decode())
        pages.assert_absent(page, RESERVED, url, ignore_case=True)


def test_the_colleagues_entered_hours_stay_visible(field, job):
    """FR-021 : sur une intervention où il est affecté, chacun voit les heures de l'équipe."""
    for name in ("detail", "hours"):
        page = html.unescape(
            field.get(reverse(f"field:{name}", args=[job.number])).content.decode()
        )
        assert "Lou Lavabo" in page and "1 h 30" in page, name
        assert "Tom Terrain" in page and "1 h 45" in page, name


@pytest.mark.parametrize(
    ("method", "name"),
    [
        ("get", "interventions:detail"),
        ("get", "interventions:hours"),
        ("post", "interventions:counted"),
        ("post", "interventions:timer_stop"),
    ],
)
def test_office_pages_and_sends_are_refused_to_the_field(field, job, method, name):
    response = getattr(field, method)(reverse(name, args=[job.number]), {"counted": "1 h"})
    assert response.status_code == 403
    job.refresh_from_db()
    assert job.counted_minutes == 150
    assert fieldwork.running_timer(job) is not None


def test_to_invoice_is_refused_to_the_field(field, job):
    assert field.get(reverse("billing:to_invoice")).status_code == 403
