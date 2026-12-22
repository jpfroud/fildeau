"""Planning d'une seule personne (rang 15 du plan des manques, D-483 ; spécification 002, FR-028).

``?personne=<numéro>`` sur le mois, la semaine et le jour : seules restent les interventions, les
absences et les urgences de cette personne, avec la couleur qu'elle a dans le planning de toute
l'équipe ; « Planning de <nom> » et « Toute l'équipe » au-dessus ; la personne suit d'une vue à
l'autre. Une valeur fausse est ignorée. Le bureau et la Direction seulement. Données fictives.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.interventions import agenda, extensions, planning, planning_person
from apps.interventions.models import Absence, Priority
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
TUESDAY, WEDNESDAY = MONDAY + timedelta(days=1), MONDAY + timedelta(days=2)
DECEMBER = date(2026, 12, 1)


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    # 9 h à Zurich, un lundi.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


@pytest.fixture
def team(bureau, direction, technicien, technicien_b):
    """Tom le lundi matin, Lou le mardi matin ; Lou en congé le mercredi."""
    mine = factories.planned(bureau, [technicien], MONDAY, "matin")
    theirs = factories.planned(bureau, [technicien_b], TUESDAY, "matin")
    Absence.objects.create(
        worker=technicien_b,
        start_date=WEDNESDAY,
        end_date=WEDNESDAY,
        period="journee",
        reason="conge",
        created_by=direction,
    )
    return mine, theirs


@pytest.mark.parametrize(
    "value", [None, "", "abc", "²", "١", "-1", "1.0", " 1", "1 ", "0", "9" * 10, "999999"]
)
def test_a_wrong_value_or_an_unknown_account_is_ignored(technicien, value):
    assert planning_person.person_from(value) is None


def test_digits_find_the_account(technicien):
    assert planning_person.person_from(str(technicien.pk)) == technicien
    assert planning_person.keep(technicien) == f"personne={technicien.pk}"
    assert planning_person.keep(None) == ""


def test_the_week_keeps_their_row_only(team, technicien, technicien_b):
    week = planning.office_week(MONDAY, today=MONDAY)
    assert {row.worker.pk for row in week.rows} >= {technicien.pk, technicien_b.pk}
    planning_person.only_week(week, technicien_b)
    assert [row.worker.pk for row in week.rows] == [technicien_b.pk]
    labels = [bar.label for bar in week.rows[0].bars if bar.away]
    assert labels == ["Congé"]


def test_the_month_keeps_their_marks_and_their_colour(team, technicien, technicien_b):
    whole = agenda.month(DECEMBER, today=MONDAY)
    colour = {marker.worker.pk: marker.color for marker in whole.legend}
    month = agenda.month(DECEMBER, today=MONDAY)
    planning_person.only_month(month, technicien_b)
    assert [(marker.worker.pk, marker.color) for marker in month.legend] == [
        (technicien_b.pk, colour[technicien_b.pk])
    ]
    days = {cell.day: cell for week in month.weeks for cell in week}
    assert days[MONDAY].chips == []
    assert [chip.marker.worker.pk for chip in days[TUESDAY].chips] == [technicien_b.pk]
    assert [(chip.marker.worker.pk, chip.absent) for chip in days[WEDNESDAY].chips] == [
        (technicien_b.pk, True)
    ]
    assert "Tom" not in days[MONDAY].sentence


def test_the_day_keeps_their_visits_and_their_line(team, technicien, technicien_b):
    mine, _theirs = team
    view = agenda.day(MONDAY, today=MONDAY)
    planning_person.only_day(view, technicien)
    assert [visit.intervention.pk for visit in view.visits] == [mine.pk]
    assert [worker.marker.worker.pk for worker in view.workers] == [technicien.pk]
    other = agenda.day(MONDAY, today=MONDAY)
    planning_person.only_day(other, technicien_b)
    assert other.visits == []
    assert [worker.marker.worker.pk for worker in other.workers] == [technicien_b.pk]


def test_the_month_marks_their_urgencies_only(bureau, technicien, technicien_b):
    job = factories.planned(bureau, [technicien], MONDAY, priority=Priority.URGENT)
    state = extensions.UrgentState("Sans réponse", "late", 0, 1, "Sans réponse")

    def read(found):
        return {item.pk: state for item in found if item.pk == job.pk}

    with extensions.use(readers=[read]):
        assert list(planning.urgent_days(MONDAY, MONDAY, worker=technicien)) == [MONDAY]
        assert planning.urgent_days(MONDAY, MONDAY, worker=technicien_b) == {}
        assert list(planning.urgent_days(MONDAY, MONDAY)) == [MONDAY]


VIEWS = [
    ("planning:month", {"mois": "2026-12"}, "?mois=2026-12"),
    ("planning:week", {"semaine": "2026-12-14"}, "?semaine=2026-12-14"),
    ("planning:day", {"jour": "2026-12-14"}, "?jour=2026-12-14"),
]


@pytest.mark.parametrize(("view", "query", "period"), VIEWS)
def test_each_view_names_the_person_and_keeps_them(
    login_client, bureau, team, technicien, technicien_b, view, query, period
):
    page = (
        login_client(bureau)
        .get(reverse(view), {**query, "personne": str(technicien.pk)})
        .content.decode()
    )
    assert f"Planning de <strong>{escape(technicien.display_name)}</strong>" in page
    assert f'<a href="{reverse(view)}{period}">Toute l\'équipe</a>' in page
    keep = f"&amp;personne={technicien.pk}"
    # Les trois onglets du planning, les deux flèches et le lien vers « Nouvelle intervention ».
    assert page.count(keep) >= 5
    assert escape(technicien_b.display_name) not in page


@pytest.mark.parametrize(("view", "query", "period"), VIEWS)
def test_a_wrong_value_shows_the_whole_team(
    login_client, bureau, team, technicien_b, view, query, period
):
    response = login_client(bureau).get(reverse(view), {**query, "personne": "²"})
    page = response.content.decode()
    assert response.status_code == 200
    assert "Planning de <strong>" not in page
    assert "Toute l'équipe" not in page
    assert escape(technicien_b.display_name) in page


@pytest.mark.parametrize(("view", "query", "period"), VIEWS)
def test_the_field_never_opens_a_planning_of_the_office(
    login_client, technicien, view, query, period
):
    response = login_client(technicien).get(
        reverse(view), {**query, "personne": str(technicien.pk)}
    )
    assert response.status_code == 403


def test_the_employee_tile_opens_their_month(login_client, bureau, technicien):
    page = login_client(bureau).get(reverse("staff:detail", args=[technicien.pk])).content.decode()
    href = f"{reverse('planning:month')}?personne={technicien.pk}"
    assert f'<a class="staff-tile i-calendar-edit" href="{href}">Planning</a>' in page
