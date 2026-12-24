"""Le planning d'une personne : ce qu'elle fait, sa « Liste », ses absences (D-832).

Le bureau et la Direction seulement : un intervenant n'ouvre aucune de ces pages. Données fictives.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.interventions import agenda, meetings, planning, planning_person
from apps.interventions.models import Absence
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
TUESDAY, WEDNESDAY = MONDAY + timedelta(days=1), MONDAY + timedelta(days=2)
DECEMBER = date(2026, 12, 1)


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


@pytest.fixture
def filled(bureau, direction, technicien, technicien_b):
    """Une intervention lundi, une séance mardi, une formation mercredi ; un collègue le lundi."""
    job = factories.planned(bureau, [technicien], MONDAY, "matin")
    other = factories.planned(bureau, [technicien_b], MONDAY, "matin")
    meetings.create_meeting(
        actor=bureau,
        people=[technicien],
        title="Séance fictive",
        kind="seance",
        start_date=TUESDAY,
        end_date=None,
        slot="matin",
        start_time=None,
        end_time=None,
        place="",
        note="",
    )
    Absence.objects.create(
        worker=technicien,
        start_date=WEDNESDAY,
        end_date=WEDNESDAY,
        period="journee",
        reason="formation",
        created_by=direction,
    )
    return job, other


def test_the_month_writes_what_they_do(filled, technicien):
    month = agenda.month(DECEMBER, today=MONDAY)
    planning_person.only_month(month, technicien)
    days = {cell.day: cell for week in month.weeks for cell in week}
    assert [work.kind for work in days[MONDAY].works] == ["job"]
    assert days[TUESDAY].works[0].text == "Séance – Séance fictive"
    assert [work.kind for work in days[WEDNESDAY].works] == ["away"]
    assert "ormation" not in days[WEDNESDAY].sentence
    assert "rien de prévu" in days[MONDAY + timedelta(days=3)].sentence
    assert not planning_person.is_empty(month)


def test_the_list_gives_each_thing_once(login_client, bureau, filled, technicien):
    job, other = filled
    client = login_client(bureau)
    page = client.get(reverse("planning:person_list"), {"personne": technicien.pk})
    text = page.content.decode()
    assert [day for day, _works in page.context["days"]] == [MONDAY, TUESDAY, WEDNESDAY]
    assert (
        text.count(reverse("interventions:detail", args=[job.number])) == 1
        and "Séance fictive" in text
    )
    assert other.number not in text and "ormation" not in text
    assert 'aria-current="page">Liste</a>' in text


def test_a_wrong_person_goes_to_the_team(login_client, bureau):
    response = login_client(bureau).get(reverse("planning:person_list"), {"personne": "²"})
    assert response["Location"] == reverse("planning:week")


def test_the_field_never_opens_the_list(login_client, technicien, technicien_b):
    for person in (technicien, technicien_b):
        response = login_client(technicien).get(
            reverse("planning:person_list"), {"personne": person.pk}
        )
        assert response.status_code == 403


@pytest.mark.parametrize("name", ["week", "month", "day", "person_list", "absences"])
def test_an_office_person_has_their_planning(login_client, bureau, direction, name):
    page = login_client(bureau).get(reverse(f"planning:{name}"), {"personne": direction.pk})
    text = page.content.decode()
    assert page.status_code == 200
    assert f"Planning de <strong>{escape(direction.display_name)}</strong>" in text


@pytest.mark.parametrize(
    ("name", "words"),
    [("week", "Rien de prévu cette semaine."), ("month", "Rien de prévu ce mois-ci.")],
)
def test_nothing_is_said_only_when_there_is_nothing(
    login_client, bureau, filled, technicien, direction, name, words
):
    client = login_client(bureau)
    full = client.get(reverse(f"planning:{name}"), {"personne": technicien.pk})
    assert words not in full.content.decode()
    empty = client.get(reverse(f"planning:{name}"), {"personne": direction.pk})
    assert words in empty.content.decode()


def test_the_absences_keep_the_person(login_client, bureau, direction, filled, technicien):
    client = login_client(bureau)
    page = client.get(reverse("planning:absences"), {"personne": technicien.pk})
    assert {absence.worker_id for absence in page.context["absences"]} == {technicien.pk}
    assert f"?ajouter&amp;personne={technicien.pk}#ajouter" in page.content.decode()
    # Les congés d'une personne du bureau se demandent dans « Congés » : rien à ajouter ici.
    office = client.get(reverse("planning:absences"), {"personne": direction.pk})
    assert "Ajouter une absence" not in office.content.decode()


def test_the_past_days_of_this_week_are_folded(bureau, technicien):
    """Un jour passé avec un travail se replie, compté ; un jour sans rien tient sur une ligne."""
    factories.planned(bureau, [technicien], MONDAY, "matin")
    week = planning.worker_week(technicien, MONDAY, today=WEDNESDAY)
    assert [day.folded for day in week.calendar][:3] == [True, False, False]
    assert week.calendar[0].count_words == "1 intervention"
    later = planning.worker_week(technicien, MONDAY + timedelta(days=7), today=WEDNESDAY)
    assert not any(day.folded for day in later.calendar)
