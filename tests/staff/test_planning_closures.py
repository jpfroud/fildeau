"""Jours fériés et fermetures au planning et sur la page « Employés » (FR-003, FR-015, R3).

Un jour férié observé ou une fermeture est « Fermé · nom », jamais « Disponible » ; tant que le
canton n'est pas choisi, personne n'est « Disponible ». Planifier ce jour-là reste possible,
avec une alerte : une urgence peut tomber un jour férié. Données fictives.
"""

from datetime import date, time

import pytest
from django.urls import reverse

from apps.core.models import SiteSettings, WorkingDay
from apps.interventions import agenda
from apps.interventions.absences import add_absence, planning_alerts
from apps.staff import holidays, leave, presence
from tests import factories, pages
from tests.staff.conftest import leave_data

pytestmark = pytest.mark.django_db

ASCENSION = date(2026, 5, 14)  # un jeudi
ORDINARY = date(2026, 5, 12)  # un mardi
SATURDAY = date(2026, 5, 16)


@pytest.fixture(autouse=True)
def hours():
    """Lundi à vendredi 07:30–12:00 et 13:00–17:00, absences confirmées."""
    WorkingDay.objects.bulk_create(
        WorkingDay(weekday=weekday)
        if weekday >= 5
        else WorkingDay(
            weekday=weekday,
            morning_start=time(7, 30),
            morning_end=time(12),
            afternoon_start=time(13),
            afternoon_end=time(17),
        )
        for weekday in range(7)
    )
    SiteSettings.objects.update_or_create(
        pk=1, defaults={"company_name": "", "absences_tracked": True}
    )


def _lines(view) -> dict:
    return {worker.marker.name: [line.text for line in worker.lines] for worker in view.workers}


def test_without_canton_nobody_is_available(login_client, bureau, technicien):
    view = agenda.day(ORDINARY)
    assert view.holidays_known is False
    assert _lines(view) == {"Tom Terrain": ["Disponibilité inconnue"]}
    page = login_client(bureau).get(reverse("planning:day"), {"jour": ORDINARY.isoformat()})
    assert "Jours fériés pas encore réglés" in page.content.decode()
    month = login_client(bureau).get(reverse("planning:month"), {"mois": "2026-05"})
    settle = "La Direction choisit le canton dans «&nbsp;Paramètres&nbsp;»."
    assert settle in month.content.decode()


def test_with_the_canton_an_ordinary_day_shows_who_is_available(geneva, technicien):
    assert _lines(agenda.day(ORDINARY)) == {"Tom Terrain": ["Disponible 07:30–12:00, 13:00–17:00"]}


def test_a_holiday_is_closed_and_never_available(login_client, bureau, geneva, technicien):
    view = agenda.day(ASCENSION)
    assert view.holiday == "Ascension"
    assert _lines(view) == {"Tom Terrain": ["Fermé · Ascension"]}
    page = login_client(bureau).get(reverse("planning:day"), {"jour": ASCENSION.isoformat()})
    assert "Entreprise fermée ce jour : Ascension." in page.content.decode()


def test_a_closed_day_chosen_for_an_appointment_is_said_at_once(
    login_client, bureau, geneva, technicien
):
    """D-828 : en jaune dès le choix du premier jour ; rien un jour ouvert, vide ou faux."""
    office, url = login_client(bureau), reverse("interventions:workers_day")

    def chosen(day):
        return pages.as_read(office.get(url, {"start_date": day}).content.decode())

    words = "Attention : le jeudi 14.05.2026 est fermé (Ascension)."
    assert f'<p class="notice" role="status">{words}</p>' in chosen(ASCENSION.isoformat())
    for day in (ORDINARY.isoformat(), "", "demain"):
        assert "Attention : le" not in chosen(day)


def test_month_and_week_mark_the_holiday(login_client, bureau, geneva, technicien):
    office = login_client(bureau)
    month = pages.as_read(
        office.get(reverse("planning:month"), {"mois": "2026-05"}).content.decode()
    )
    assert "Fermé · Ascension" in month
    assert "jeudi 14.05.2026, fermé : Ascension" in month
    assert "Jours fériés pas encore réglés" not in month
    week = office.get(reverse("planning:week"), {"semaine": "2026-05-11"}).content.decode()
    assert 'class="emp-closed-label" aria-hidden="true" title="Ascension">Fermé</span>' in week
    assert ", fermé : Ascension" in week


def test_a_closure_is_closed_like_a_holiday(direction, geneva, technicien):
    holidays.add_closure(
        start_date=ORDINARY, end_date=ORDINARY, label="Inventaire", actor=direction
    )
    assert _lines(agenda.day(ORDINARY)) == {"Tom Terrain": ["Fermé · Inventaire"]}


def test_work_on_a_holiday_is_shown_and_announced_without_blocking(bureau, geneva, technicien):
    planned = factories.planned(
        bureau, [technicien], ASCENSION, "heure", start_time=time(8), end_time=time(10)
    )
    assert _lines(agenda.day(ASCENSION)) == {"Tom Terrain": ["En intervention 08:00–10:00"]}
    assert "Attention : le jeudi 14.05.2026 est fermé (Ascension)." in planning_alerts(planned)


def test_the_state_of_the_day_follows_the_rules_in_order(
    direction, bureau, technicien, technicien_b, make_user, geneva
):
    away = make_user("absent.test", role="technicien", last_name="Absent")
    off = make_user("ancien.test", role="technicien", is_active=False)
    leave.add_leave(bureau, leave_data(ASCENSION), actor=direction)
    add_absence(
        worker=away,
        start_date=ASCENSION,
        end_date=ASCENSION,
        period="matin",
        reason="formation",
        actor=direction,
    )
    factories.planned(bureau, [technicien], ASCENSION)
    people = [direction, bureau, technicien, technicien_b, away, off]
    states = presence.presences(people, ASCENSION)
    assert {user.username: states[user.pk].label for user in people} == {
        "direction.test": "Férié",
        "bureau.test": "En congé aujourd'hui",
        "technicien.test": "En intervention",
        "technicien.b.test": "Férié",
        "absent.test": "Absent ce matin",
        "ancien.test": "Désactivé",
    }
    assert presence.presence(technicien_b, ORDINARY).label == "En poste"
    assert presence.presence(technicien_b, SATURDAY).label == "Fermé"
    holidays.add_closure(
        start_date=ORDINARY, end_date=ORDINARY, label="Inventaire", actor=direction
    )
    assert presence.presence(technicien_b, ORDINARY).label == "Fermé"
