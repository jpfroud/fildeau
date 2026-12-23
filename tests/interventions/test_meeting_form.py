"""Rendez-vous simples : ce que la recette a demandé au formulaire et au retour (D-830).

Tout ce qui manque dit en une fois, la fin proposée, la journée de chacun sous son nom, le retour
au planning d'où l'on vient, un rendez-vous déjà retiré. Données fictives.
"""

from datetime import UTC, date, datetime, time

import pytest
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from apps.interventions import agenda, meetings, planning
from apps.interventions.forms_meetings import OFFER_DAY, MeetingForm, one_hour_after
from apps.interventions.models import Absence, Meeting
from tests import factories

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 21)  # lundi
DAY = date(2026, 12, 23)  # mercredi


@pytest.fixture(autouse=True)
def frozen(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 21, 8, 0, tzinfo=UTC))
    monkeypatch.setattr(planning, "today", lambda: TODAY)


def payload(people=(), **data):
    values = {
        "title": "Visite fictive",
        "kind": "visite",
        "start_date": "2026-12-23",
        "end_date": "",
        "slot": "heure",
        "start_time": "10:00",
        "end_time": "",
        "people": [person.pk for person in people],
        "place": "",
        "note": "",
    }
    values.update(data)
    return values


def noted(actor, people, **extra) -> Meeting:
    values = {
        "title": "Visite fictive",
        "kind": "visite",
        "start_date": DAY,
        "end_date": None,
        "slot": "heure",
        "start_time": time(10, 0),
        "end_time": time(11, 0),
        "place": "",
        "note": "",
    }
    return meetings.create_meeting(actor=actor, people=people, **(values | extra)).meeting


def said(response) -> list[str]:
    return [str(message) for message in get_messages(response.wsgi_request)]


def test_everything_missing_is_said_at_once():
    form = MeetingForm(payload(title="", start_date="", start_time="", slot=""))
    assert {"title", "start_date", "slot", "people"} <= set(form.errors)
    form = MeetingForm(payload(title="", kind="offre", start_date=""))
    assert form.errors["start_date"] == [OFFER_DAY]
    assert "title" in form.errors


def test_the_end_is_one_hour_after_the_start(login_client, bureau, technicien):
    assert one_hour_after(time(10, 30)) == time(11, 30)
    assert one_hour_after(time(23, 30)) == time(23, 59)
    login_client(bureau).post(reverse("planning:meeting_new"), payload([technicien]))
    meeting = Meeting.objects.get()
    assert (meeting.start_time, meeting.end_time) == (time(10, 0), time(11, 0))


def test_each_person_shows_their_day_without_the_reason(
    login_client, bureau, direction, technicien, technicien_b
):
    factories.planned(bureau, [technicien], DAY, "matin")
    Absence.objects.create(
        worker=technicien_b,
        start_date=DAY,
        end_date=DAY,
        period="journee",
        reason="formation",
        created_by=direction,
    )
    page = login_client(bureau).get(
        reverse("planning:meeting_people"),
        {"start_date": "2026-12-23", "people": [technicien_b.pk]},
    )
    text = page.content.decode()
    assert page.status_code == 200
    assert 'class="is-away"' in text and "away-line" in text
    assert "ormation" not in text
    rows = {str(choice.choice_label): lines for choice, lines in page.context["form"].people_rows()}
    assert rows[technicien.display_name]
    assert f'value="{technicien_b.pk}"' in text and "checked" in text
    assert not Meeting.objects.exists()


def test_the_meeting_being_changed_is_not_another_work(login_client, bureau, technicien):
    meeting = noted(bureau, [technicien])
    before = agenda.worker_lines(DAY, extra=[technicien])[technicien.pk]
    after = agenda.worker_lines(DAY, extra=[technicien], leaving=meeting)[technicien.pk]
    assert any("En rendez-vous" in line.text for line in before)
    assert not any("En rendez-vous" in line.text for line in after)
    url = reverse("planning:meeting_people")
    client = login_client(bureau)
    ask = {"start_date": "2026-12-23"}
    assert "En rendez-vous" in client.get(url, ask).content.decode()
    ask["rendez_vous"] = meeting.pk
    assert "En rendez-vous" not in client.get(url, ask).content.decode()


@pytest.mark.parametrize("query", [{}, {"start_date": "nimporte", "rendez_vous": "²"}])
def test_a_wrong_day_shows_the_names_only(login_client, bureau, technicien, query):
    page = login_client(bureau).get(reverse("planning:meeting_people"), query)
    assert page.status_code == 200
    assert technicien.display_name in page.content.decode()


def test_the_field_never_sees_the_day_of_others(login_client, technicien):
    page = login_client(technicien).get(
        reverse("planning:meeting_people"), {"start_date": "2026-12-23"}
    )
    assert page.status_code == 403


def test_noted_from_the_planning_it_goes_back_there(login_client, bureau, technicien):
    client = login_client(bureau)
    day = reverse("planning:day") + "?jour=2026-12-23"
    client.get(day)
    page = client.get(
        reverse("planning:meeting_new") + "?jour=2026-12-23", HTTP_REFERER=f"http://testserver{day}"
    )
    assert page.context["cancel_url"] == day
    response = client.post(reverse("planning:meeting_new"), payload([technicien]))
    assert response["Location"] == day
    sheet = reverse("planning:meeting", args=[Meeting.objects.get().pk])
    assert any(f'<a href="{sheet}">Voir la fiche</a>' in text for text in said(response))


def test_a_colleague_already_removed_it(login_client, bureau, technicien):
    meeting = noted(bureau, [technicien])
    meetings.remove_meeting(meeting.pk, actor=bureau)
    client = login_client(bureau)
    for name in ("meeting_edit", "meeting_remove"):
        response = client.get(reverse(f"planning:{name}", args=[meeting.pk]))
        assert response["Location"] == reverse("planning:week") + "?semaine=2026-12-21"
        assert "Ce rendez-vous a déjà été retiré." in said(response)
    assert client.get(reverse("planning:meeting_edit", args=[999999])).status_code == 404
