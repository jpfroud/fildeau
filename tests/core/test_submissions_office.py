"""Nouveau chantier, nouvelle étape et nouvel entretien ne s'enregistrent qu'une fois (D-906) :
double appui, réponse perdue puis renvoi, même au même instant. Données fictives."""

from dataclasses import replace
from datetime import timedelta

import pytest
from django.urls import reverse

from apps.core.models import FormSubmission
from apps.core.submissions import ARRIVED
from apps.directory.models import Requester
from apps.maintenance.models import MaintenanceRule
from apps.worksites.models import Step, Worksite
from tests import factories
from tests.locks import race
from tests.worksites import make

from .test_submissions import TOKEN, Page

pytestmark = pytest.mark.django_db
FORMS = ("chantier", "étape", "entretien")


@pytest.fixture
def pages(login_client, bureau) -> dict[str, Page]:
    office = login_client(bureau)
    site = make.worksite(bureau)
    agency = factories.requester(name="Régie Fictive SA")
    place = factories.location(factories.building(managing_agency=agency))
    day = (make.today() + timedelta(days=30)).isoformat()
    return {
        "chantier": Page(
            office,
            reverse("worksites:create"),
            lambda: {
                "name": "Villa à ouvrir",
                "requester_name": "Client neuf",
                "requester_kind": "regie",
                "building_id": site.building_id,
            },
            Worksite.objects.filter(name="Villa à ouvrir"),
            "Villa à ouvrir",
        ),
        "étape": Page(
            office,
            reverse("worksites:step_add", args=[site.number]),
            lambda: {"label": "Pose", "start_date": day, "end_date": day, "slot": "journee"},
            Step.objects.filter(label="Pose"),
            "Pose",
        ),
        "entretien": Page(
            office,
            reverse("maintenance:create") + f"?lieu={place.pk}",
            lambda: {
                "location": place.pk,
                "requester_id": agency.pk,
                "subject": "Contrôle annuel",
                "description": "Contrôle fictif.",
                "every": "1",
                "unit": "year",
                "next_due": day,
                "lead_days": "30",
            },
            MaintenanceRule.objects.all(),
            "Contrôle annuel",
        ),
    }


@pytest.mark.parametrize("name", FORMS)
def test_sent_again_it_records_nothing_more_and_says_so(pages, name):
    page = pages[name]
    token = page.token()
    assert (page.send(token).status_code, page.count()) == (302, 1)
    clients = Requester.objects.count()
    again = page.send(token)
    assert (again.status_code, page.count()) == (302, 1)
    assert Requester.objects.count() == clients  # pas de client en double non plus
    arrival = page.client.get(again.url).content.decode()
    assert ARRIVED in arrival and page.shown in arrival
    # Une page rouverte en crée un autre, même identique : deux saisies voulues restent deux.
    assert page.send(page.token()).status_code == 302
    assert page.count() == 2


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("name", FORMS)
def test_two_sends_at_the_same_moment_record_once(pages, login_client, bureau, name):
    page = pages[name]
    other = replace(page, client=login_client(bureau))
    token = page.token()
    outcomes = race(lambda: page.send(token), lambda: other.send(token))
    assert [outcomes[key].status_code for key in ("first", "second")] == [302, 302]
    assert page.count() == 1


@pytest.mark.parametrize("name", FORMS)
def test_a_page_opened_before_the_update_still_records(pages, name):
    """Sans jeton (D-071), la saisie passe comme avant."""
    page = pages[name]
    assert (page.send().status_code, page.count()) == (302, 1)
    assert not FormSubmission.objects.exists()


@pytest.mark.parametrize(
    ("name", "wrong"),
    [("chantier", {"name": ""}), ("étape", {"label": ""}), ("entretien", {"subject": ""})],
)
def test_a_refused_entry_keeps_its_token(pages, name, wrong):
    page = pages[name]
    token = page.token()
    refused = page.send(token, **wrong)
    assert refused.status_code == 200
    assert TOKEN.findall(refused.content.decode()) == [token]
    assert (page.send(token).status_code, page.count()) == (302, 1)
