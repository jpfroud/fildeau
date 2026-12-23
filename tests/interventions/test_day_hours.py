"""Heures d'un travail de plusieurs jours, une ligne par jour et par personne (recette R14-4).

D-764 : le total du jour en tête, les morceaux en petit dessous, comme le PDF ; sur la fiche
du bureau, sur le rapport et sur « Heures saisies » au téléphone.
"""

from datetime import date, time

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.interventions.models import TimeEntry
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY, TUESDAY = date(2026, 12, 14), date(2026, 12, 15)
DOT = '<span class="dot"> </span>'
# Une durée ne se coupe pas en fin de ligne (liste t1, V1).
LONG, SHORT = "7\u00a0h\u00a035", "1\u00a0h\u00a030"


@pytest.fixture
def worked(bureau, technicien, technicien_b):
    """Lundi à deux, le matin et l'après-midi (deux morceaux à cause de la pause de midi) ;
    mardi, une durée seule. Écrites par le premier, comme « Saisir des heures » pour deux."""
    job = factories.planned(bureau, [technicien, technicien_b], timezone.localdate())
    for worker in (technicien, technicien_b):
        for start, end in ((time(7, 55), time(12)), (time(13), time(16, 30))):
            TimeEntry.objects.create(
                intervention=job,
                worker=worker,
                day=MONDAY,
                start_time=start,
                end_time=end,
                entered_by=technicien,
            )
    TimeEntry.objects.create(
        intervention=job, worker=technicien, day=TUESDAY, duration_minutes=90, entered_by=technicien
    )
    return job


def test_the_office_sheet_reads_one_line_per_day_and_person(
    login_client, bureau, technicien, technicien_b, worked
):
    page = login_client(bureau).get(reverse("interventions:detail", args=[worked.number]))
    page = page.content.decode()
    table = page[page.index('<table class="hours-cards">') : page.index("</table>")]
    assert table.count('<td class="hc-who">') == 3  # au lieu de cinq morceaux
    monday = (
        '<td class="hc-day">lundi 14.12</td><td class="hc-hours"><span class="hc-total">'
        f"{LONG}"
        f'</span><span class="hc-spans">07:55–12:00{DOT}13:00–16:30</span></td>'
    )
    assert table.count(monday) == 2
    for worker in (technicien, technicien_b):
        assert f'<td class="hc-who">{escape(worker.display_name)}</td>{monday}' in table
    tuesday = (
        f'<td class="hc-day">mardi 15.12</td><td class="hc-hours"><span class="hc-total">{SHORT}'
    )
    assert f"{tuesday}</span></td>" in table  # une durée seule : rien dessous
    by = f'<td class="hc-by" data-label="Saisi par">{escape(technicien.display_name)}</td>'
    assert table.count(by) == 3


def test_the_phone_reads_one_line_per_day_and_person(login_client, technicien, worked):
    field = login_client(technicien)
    name = escape(technicien.display_name)
    report = field.get(reverse("field:visit", args=[worked.number])).content.decode()
    assert report.count('<span class="hour-head">') == 3
    assert (
        f'<span class="hour-head">lundi 14.12{DOT}{name}{DOT}{LONG}</span>'
        f'<span class="hour-spans">07:55–12:00{DOT}13:00–16:30</span>'
    ) in report
    assert f'<span class="hour-head">mardi 15.12{DOT}{name}{DOT}{SHORT}</span></li>' in report
    hours = field.get(reverse("field:hours", args=[worked.number])).content.decode()
    assert hours.count('<p class="hour-head">') == 3
    assert f'<p class="hour-head">lundi 14.12{DOT}{name}{DOT}{LONG}</p>' in hours
    # Chaque morceau garde son « Retirer » : il les a tous écrits.
    for entry in TimeEntry.objects.filter(intervention=worked):
        assert reverse("field:hours_remove", args=[worked.number, entry.pk]) in hours
    assert hours.index("07:55–12:00 (4 h 05)") < hours.index("13:00–16:30 (3 h 30)")
