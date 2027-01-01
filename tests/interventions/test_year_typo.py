"""Une année hors du planning est une faute de frappe (D-897) : « 27 » s'envoie 0027.

Elle est refusée partout où un rendez-vous s'écrit ; une date déjà enregistrée avant ce contrôle
n'empêche plus d'ouvrir les fiches, pour la corriger. Données fictives.
"""

import uuid
from datetime import date

import pytest
from django.urls import reverse

from apps.interventions.appointments import YEAR_TYPO
from apps.interventions.models import Intervention, Meeting, Status
from tests import factories
from tests.interventions.test_create_once import PHONE_CALL

pytestmark = pytest.mark.django_db

WRONG = ["0027-01-15", "9999-12-31", "2101-01-01"]


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _plan(office, job, day, worker, end=""):
    data = {
        "start_date": day,
        "end_date": end,
        "slot": "matin",
        "workers": [worker.pk],
        "version": job.version,
    }
    return office.post(reverse("interventions:plan", args=[job.number]), data)


@pytest.mark.parametrize("day", WRONG)
def test_planning_refuses_the_year(office, bureau, technicien, day):
    job = factories.intervention(bureau)
    response = _plan(office, job, day, technicien)
    assert response.context["form"].errors == {"start_date": [YEAR_TYPO]}
    job.refresh_from_db()
    assert job.status == Status.A_PLANIFIER


def test_planning_refuses_the_year_of_the_last_day(office, bureau, technicien):
    job = factories.intervention(bureau)
    response = _plan(office, job, "2100-12-31", technicien, end="2101-01-02")
    assert response.context["form"].errors == {"end_date": [YEAR_TYPO]}


@pytest.mark.parametrize("day", WRONG)
def test_a_new_intervention_refuses_the_year(office, technicien, day):
    data = {"start_date": day, "slot": "matin", "workers": [technicien.pk]}
    data |= {**PHONE_CALL, "token": str(uuid.uuid4())}
    response = office.post(reverse("interventions:create"), data)
    assert response.status_code == 200 and not Intervention.objects.exists()


@pytest.mark.parametrize("kind", ["visite", "offre"])
@pytest.mark.parametrize("day", WRONG)
def test_a_meeting_refuses_the_year(office, technicien, kind, day):
    url = reverse("planning:meeting_new")
    fields = office.get(url).context["form"]
    data = {field.html_name: field.value() or "" for field in fields}
    data |= {"kind": kind, "title": "Visite", "start_date": day, "slot": "matin"}
    data["people"] = [technicien.pk]
    response = office.post(url, data)
    assert YEAR_TYPO in response.context["form"].errors["start_date"]
    assert not Meeting.objects.exists()


def test_a_date_already_saved_still_opens(office, login_client, bureau, technicien):
    job = factories.planned(bureau, [technicien], date(2027, 1, 15))
    last = date(9999, 12, 31)
    Intervention.objects.filter(pk=job.pk).update(
        appointment_start_date=last, appointment_end_date=last
    )
    for name in ("interventions:detail", "interventions:plan"):
        assert office.get(reverse(name, args=[job.number])).status_code == 200
    field = login_client(technicien)
    assert field.get(reverse("field:detail", args=[job.number])).status_code == 200
