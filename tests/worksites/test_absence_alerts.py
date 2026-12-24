"""Recette R28-7 et R46-1 (D-648) : l'avertissement d'une absence ou d'un congé cite les étapes
de chantier de la personne, comme ses interventions ; pas celles d'un autre ni hors des jours.
Recette R46-4 (D-649) : la demande de congé montre, avant « Accepter », le travail déjà prévu ces
jours-là, avec un lien vers chacun, et le congé accepté le garde tant qu'il reste à redonner."""

import html
import re
from datetime import timedelta

import pytest
from django.urls import reverse

from apps.interventions import meetings, planned
from apps.interventions.absences import add_absence
from apps.interventions.appointments import Appointment
from apps.staff import leave
from tests import factories
from tests.staff.conftest import leave_data, next_monday
from tests.worksites import make

pytestmark = pytest.mark.django_db


def test_the_absence_warning_cites_the_worksite_steps(direction, technicien, technicien_b):
    site = make.worksite(direction, team=(technicien, technicien_b))
    start = make.workday(10)
    step = make.step(
        site, direction, start=start, end=start + timedelta(days=1), team=(technicien,)
    )
    make.step(site, direction, label="Finitions", start=start, end=start, team=(technicien_b,))
    later = make.step(
        site, direction, label="Toiture", start=start + timedelta(days=30), team=(technicien,)
    )
    added = add_absence(
        worker=technicien,
        start_date=start,
        end_date=start + timedelta(days=3),
        period="journee",
        reason="conge",
        actor=direction,
    )
    steps = [alert for alert in added.alerts if "est dans l'équipe de" in alert]
    assert len(steps) == 1 and f"« {step.label} » du chantier {site.number}" in steps[0]
    assert later.label not in " ".join(added.alerts)
    (work,) = planned.site_steps(technicien, start, start + timedelta(days=3))
    assert work.days == (start, start + timedelta(days=1)) and work.url.endswith(f"/{site.number}/")


def _page(response) -> str:
    return html.unescape(response.content.decode()).replace("\xa0", " ")


def _visit(actor, worker, day, slot):
    return meetings.create_meeting(
        actor=actor,
        people=[worker],
        title="Visite fictive",
        kind="visite",
        start_date=day,
        end_date=None,
        slot=slot,
        start_time=None,
        end_time=None,
        place="",
        note="",
    ).meeting


def test_the_leave_request_lists_the_work_planned_before_accepting(
    login_client, direction, technicien, technicien_b
):
    monday = next_monday()
    tuesday, wednesday = monday + timedelta(days=1), monday + timedelta(days=2)
    intervention = factories.planned(direction, [technicien], wednesday)
    later = factories.planned(direction, [technicien], monday + timedelta(days=14))
    other = factories.planned(direction, [technicien_b], wednesday)
    meeting = _visit(direction, technicien, tuesday, "matin")
    site = make.worksite(direction, team=(technicien,))
    make.step(
        site,
        direction,
        start=monday + timedelta(days=3),
        end=monday + timedelta(days=8),
        team=(technicien,),
    )
    asked = leave.request_leave(leave_data(monday, monday + timedelta(days=4)), actor=technicien)
    client = login_client(direction)
    page = _page(client.get(reverse("staff:leave")))
    assert page.count("Déjà prévu ces jours-là") == 1
    assert f'<a href="{reverse("interventions:detail", args=[intervention.number])}">' in page
    read = re.sub(r"<[^>]+>", "", page)  # le numéro est gardé entier, le lieu suit (D-842)
    assert re.search(rf"L'intervention {intervention.number}, [^<]*, le [a-z]+ \d", read)
    assert f'<a href="{reverse("planning:meeting", args=[meeting.pk])}">' in page
    assert re.search(r"Le rendez-vous « Visite fictive »(, [^<]+)?, le ", read)
    assert re.search(rf"L'étape « Gros œuvre » du chantier {site.number}(, [^<]+)?, du ", read)
    assert later.number not in page and other.number not in page
    # Accepté, le congé garde la liste tant que le travail n'est pas redonné.
    client.post(reverse("staff:leave_accept", args=[asked.pk]))
    asked.refresh_from_db()
    assert asked.status == "accepted"
    page = _page(client.get(reverse("staff:leave")))
    assert page.count("Déjà prévu ces jours-là") == 1 and intervention.number in page
    # Jamais sur « Mes congés » : les liens mènent à des pages du bureau.
    mine = _page(login_client(technicien).get(reverse("staff:my_leave")))
    assert "Déjà prévu" not in mine and intervention.number not in mine


def test_planned_work_keeps_the_half_days_of_the_leave(direction, technicien):
    monday = next_monday()
    tuesday = monday + timedelta(days=1)
    intervention = factories.planned(direction, [technicien], tuesday, "apres_midi")
    _visit(direction, technicien, tuesday, "matin")
    afternoon = planned.work_during(technicien, Appointment(tuesday, tuesday, "apres_midi"))
    assert [work.label for work in afternoon] == [f"l'intervention {intervention.number}"]
    assert afternoon[0].when.startswith("le ") and afternoon[0].days == (tuesday,)
    week = planned.work_during(
        technicien, Appointment(monday, monday + timedelta(days=4), "journee")
    )
    assert [work.label for work in week] == [
        f"l'intervention {intervention.number}",
        "le rendez-vous « Visite fictive »",
    ]
