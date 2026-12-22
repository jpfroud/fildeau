"""État du jour des employés et jours de travail (lot F6, spec 015, US6, D-268, FR-031).

« Ne travaille pas » (ton « off ») après « Fermé » et avant « En poste » ; appelée en urgence ce
jour-là, la personne est « En intervention ». Données fictives seulement.
"""

from datetime import date, time, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.core.models import WorkingDay
from apps.interventions import extensions
from apps.interventions.absences import add_absence
from apps.staff import holidays
from apps.staff.models import HALF_DAY_FIELDS, WorkSchedule
from apps.staff.presence import CLOSED, NOT_WORKING, PRESENT, WORKING, presences
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2027, 1, 11)
FRIDAY = MONDAY + timedelta(days=4)


@pytest.fixture
def company_hours(db):
    for weekday in range(7):
        open_day = weekday < 5
        WorkingDay.objects.update_or_create(
            weekday=weekday,
            defaults={
                "morning_start": time(7, 30) if open_day else None,
                "morning_end": time(12) if open_day else None,
                "afternoon_start": time(13) if open_day else None,
                "afternoon_end": time(16, 30) if open_day else None,
            },
        )


@pytest.fixture
def monday_to_thursday(direction, technicien):
    return WorkSchedule.objects.create(
        employee=technicien,
        valid_from=MONDAY,
        created_by=direction,
        **{name: not name.startswith(("friday", "saturday", "sunday")) for name in HALF_DAY_FIELDS},
    )


def test_not_working_on_a_day_without_a_worked_half_day(
    company_hours, monday_to_thursday, technicien, technicien_b
):
    found = presences([technicien, technicien_b], FRIDAY)
    assert found[technicien.pk] == NOT_WORKING
    assert (NOT_WORKING.label, NOT_WORKING.tone) == ("Ne travaille pas", "off")
    assert found[technicien_b.pk] == PRESENT
    assert presences([technicien], MONDAY)[technicien.pk] == PRESENT
    assert presences([technicien], FRIDAY - timedelta(days=7))[technicien.pk] == PRESENT


def test_closed_comes_first(company_hours, monday_to_thursday, direction, technicien):
    holidays.add_closure(start_date=FRIDAY, end_date=FRIDAY, label="Pont fictif", actor=direction)
    assert presences([technicien], FRIDAY)[technicien.pk] == CLOSED
    assert presences([technicien], FRIDAY + timedelta(days=1))[technicien.pk] == CLOSED


def test_called_on_a_day_off_she_is_working(company_hours, monday_to_thursday, bureau, technicien):
    factories.planned(bureau, [technicien], FRIDAY, "heure", start_time=time(19), end_time=time(20))
    assert presences([technicien], FRIDAY)[technicien.pk] == WORKING


def test_without_company_hours_only_an_empty_schedule_counts(direction, technicien):
    WorkSchedule.objects.create(
        employee=technicien,
        valid_from=MONDAY,
        created_by=direction,
        **dict.fromkeys(HALF_DAY_FIELDS, False),
    )
    assert presences([technicien], MONDAY)[technicien.pk] == NOT_WORKING


# Point vert du tableau de bord (s1-13, lot L8) ------------------------------------------------


def test_the_dashboard_marks_who_is_in_today(
    monkeypatch, login_client, bureau, technicien, technicien_b
):
    monkeypatch.setattr(timezone, "localdate", lambda *args, **kwargs: MONDAY)
    add_absence(
        worker=technicien_b,
        start_date=MONDAY,
        end_date=MONDAY,
        period="journee",
        reason="autre",
        actor=bureau,
    )
    office = login_client(bureau)
    page = office.get("/").content.decode()
    # En poste : le point, son infobulle et le mot pour les lecteurs d'écran.
    dot = '<span class="presence-dot" title="En poste aujourd\'hui" aria-hidden="true"></span>'
    assert page.count('class="presence-dot"') == page.count(dot) == 1
    assert "Tom Terrain, en poste aujourd'hui</span>" in page
    # Absente : ni point ni mot.
    assert '<span class="visually-hidden">Lou Lavabo</span>' in page
    factories.planned(bureau, [technicien], MONDAY)
    assert "Tom Terrain, en intervention aujourd'hui</span>" in office.get("/").content.decode()
    # Le planning d'une semaine n'est pas celui du jour : sans point.
    assert "presence-dot" not in office.get(reverse("planning:week")).content.decode()


def test_presences_are_read_once_for_the_whole_team(bureau, make_user, django_assert_num_queries):
    team = [make_user(f"equipe.{n}.test", role="technicien") for n in range(6)]
    with CaptureQueriesContext(connection) as alone:
        assert extensions.presences(team[:1], MONDAY)[team[0].pk] == PRESENT
    with django_assert_num_queries(len(alone)):
        assert len(extensions.presences(team, MONDAY)) == 6
    # L'application ne sait pas quand un sous-traitant travaille : elle n'en dit rien.
    outside = factories.subcontractor(factories.company(bureau))
    assert extensions.presences([outside], MONDAY) == {}
    with extensions.use():
        assert extensions.presences(team, MONDAY) == {}
