"""Rien de ce qui est réservé au bureau n'arrive au terrain (lot F6, spec 015, FR-021, SC-004).

Une intervention a une durée comptée, un dépassement et un chronomètre qui tourne : chaque page
servie au technicien est relue (valeurs tirées au sort retirées) sans « Durée comptée »,
« facturable », « Dépassement », « À facturer » ni « CHF ». Les pages et envois du bureau lui
répondent 403. Les heures saisies de ses collègues sur l'intervention restent visibles.
"""

import html
import uuid
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions import fieldwork, planning
from apps.interventions.models import Intervention, TimeEntry
from apps.timesheets import days, rules
from apps.timesheets.models import WeekValidation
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
        reverse("timesheets:my_overtime_add"),
        reverse("timesheets:my_request_new"),
    ]


def test_no_field_page_shows_what_is_reserved_to_the_office(field, job):
    for url in _field_pages(job):
        response = field.get(url)
        assert response.status_code == 200, url
        page = html.unescape(response.content.decode())
        pages.assert_absent(page, RESERVED, url, ignore_case=True)


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("timesheets:my_overtime_add", {"duration": "abc"}),
        ("timesheets:my_request_new", {"message": ""}),
    ],
)
def test_a_refused_field_form_shows_nothing_reserved(field, job, today, name, data):
    """Un envoi refusé rend le formulaire avec son message (200), sans rien de réservé."""
    url = reverse(name)
    response = field.post(url, {"day": today.isoformat(), **data})
    assert response.status_code == 200
    page = html.unescape(response.content.decode())
    assert 'role="alert"' in page
    pages.assert_absent(page, RESERVED, url, ignore_case=True)


def test_a_validated_week_read_from_its_record_shows_nothing_reserved(
    field, job, technicien, direction, today
):
    """« Mes heures » d'une semaine validée se lit dans son relevé : rien de réservé non plus."""
    monday = planning.monday_of(today)
    now = timezone.now()
    live = days.read([technicien], monday, monday + timedelta(days=6), now=now)
    WeekValidation.objects.create(
        worker=technicien,
        monday=monday,
        validated_by=direction,
        validated_at=now,
        snapshot=rules.snapshot(
            live.week(technicien.pk, monday), hours_set=True, holidays_known=True
        ),
    )
    url = reverse("timesheets:mine") + f"?semaine={monday:%Y-%m-%d}"
    page = html.unescape(field.get(url).content.decode())
    assert "Validée le" in page
    pages.assert_absent(page, RESERVED, url, ignore_case=True)


def test_the_colleagues_entered_hours_stay_visible(field, job):
    """FR-021 : sur une intervention où il est affecté, chacun voit les heures de l'équipe : leur
    total dans la tuile « Heures » de la fiche (D-402), jamais la durée comptée ; chaque saisie
    sur la page des heures."""
    page = html.unescape(field.get(reverse("field:detail", args=[job.number])).content.decode())
    assert "3 h 15" in page and "2 h 30" not in page
    page = html.unescape(field.get(reverse("field:hours", args=[job.number])).content.decode())
    assert "Lou Lavabo" in page and "1 h 30" in page
    assert "Tom Terrain" in page and "1 h 45" in page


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
