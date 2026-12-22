"""Retour de la fiche à la page d'où l'on vient, filtres compris (N-G10, t1 n° 2)."""

import pytest
from django.urls import reverse

from apps.core import back
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _back_link(page: str) -> str:
    start = page.index('<a class="back"')
    return page[start : page.index("</a>", start)]


def test_the_sheet_returns_to_the_list_it_came_from_with_its_filters(office, bureau):
    job = factories.intervention(bureau)
    tracking = reverse("billing:tracking")
    office.get(tracking, {"q": "fuite", "etat": "toutes"})
    page = office.get(reverse("interventions:detail", args=[job.number])).content.decode()
    link = _back_link(page)
    assert f'href="{tracking}?q=fuite&amp;etat=toutes"' in link
    assert "Retour au suivi" in link
    # D'une autre liste, puis de la recherche : la dernière page vue.
    office.get(reverse("billing:to_invoice"))
    page = office.get(reverse("interventions:detail", args=[job.number])).content.decode()
    assert "Retour à « À facturer »" in _back_link(page)
    office.get(reverse("search"), {"q": "robinet"})
    page = office.get(reverse("interventions:detail", args=[job.number])).content.decode()
    assert f'href="{reverse("search")}?q=robinet"' in _back_link(page)


def test_a_sheet_opened_first_returns_to_what_is_left_to_plan(office, bureau):
    job = factories.intervention(bureau)
    page = office.get(reverse("interventions:detail", args=[job.number])).content.decode()
    link = _back_link(page)
    assert f'href="{reverse("interventions:list")}"' in link
    assert "Retour à « À planifier »" in link


def test_inner_pages_keep_the_way_back(office, bureau):
    """« Modifier » puis la fiche : le retour reste la liste d'avant."""
    job = factories.intervention(bureau)
    office.get(reverse("billing:to_reschedule"))
    office.get(reverse("interventions:update", args=[job.number]))
    page = office.get(reverse("interventions:detail", args=[job.number])).content.decode()
    assert "Retour à « À reprogrammer »" in _back_link(page)


def test_a_new_intervention_returns_where_it_was_asked(office, bureau):
    office.get(reverse("planning:week"))
    page = office.get(reverse("interventions:create")).content.decode()
    assert "Retour au planning" in _back_link(page)


@pytest.mark.parametrize(
    "stored",
    [
        {"path": "//ailleurs.example/", "label": "Ailleurs"},
        {"path": "https://ailleurs.example/", "label": "Ailleurs"},
        {"path": "/pas-une-page-de-l-application/", "label": "Ailleurs"},
        {"path": "/\\ailleurs.example/", "label": "Ailleurs"},
        {"path": "/suivi/", "label": ""},
        "/suivi/",
    ],
)
def test_only_a_page_of_the_application_is_given_back(rf, stored):
    request = rf.get("/")
    request.session = {back.KEY: stored}
    assert back.back_to(request, "/interventions/", "Par défaut") == (
        "/interventions/",
        "Par défaut",
    )


def test_a_page_of_the_application_is_given_back(rf):
    request = rf.get("/")
    request.session = {back.KEY: {"path": "/suivi/?q=a%26b", "label": "Retour au suivi"}}
    assert back.back_to(request, "/interventions/", "x") == ("/suivi/?q=a%26b", "Retour au suivi")


def test_a_refused_page_is_not_remembered(login_client, technicien, bureau):
    """Une page refusée (403) ne devient jamais le retour."""
    client = login_client(technicien)
    assert client.get(reverse("billing:tracking")).status_code == 403
    assert back.KEY not in client.session
