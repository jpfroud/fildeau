"""Registre des encadrés de la fiche d'un chantier (lot F8, étendu par le lot F9) : chaque app du
dessus choisit les onglets où son encadré se montre ; aucune lecture pour les autres onglets."""

import pytest
from django.urls import reverse
from django.utils.html import format_html

from apps.worksites import boxes
from tests.worksites import make

pytestmark = pytest.mark.django_db

TABS = ("etapes", "photos", "plans", "documents")


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, team=[technicien])


def _page(client, site, tab) -> str:
    response = client.get(reverse("worksites:detail", args=[site.number]), {"onglet": tab})
    assert response.status_code == 200
    return response.content.decode()


def _maker(calls):
    def maker(request, worksite):
        calls.append(request.GET.get("onglet"))
        return format_html('<aside class="box-test">Encadré {}</aside>', worksite.number)

    return maker


def test_without_an_app_no_tab_shows_a_box(office, site):
    with boxes.use():
        for tab in TABS:
            assert "box-test" not in _page(office, site, tab)


def test_a_box_without_tabs_shows_under_the_plans_and_documents(office, site):
    calls = []
    with boxes.use([_maker(calls)]):
        shown = {tab: "box-test" in _page(office, site, tab) for tab in TABS}
    assert shown == {"etapes": False, "photos": False, "plans": True, "documents": True}
    assert calls == ["plans", "documents"]


@pytest.mark.parametrize("client_name", ["office", "field"])
def test_a_box_for_the_steps_shows_there_only(request, site, client_name):
    client = request.getfixturevalue(client_name)
    calls = []
    with boxes.use([(_maker(calls), ("etapes",))]):
        shown = {tab: "box-test" in _page(client, site, tab) for tab in TABS}
    assert shown == {"etapes": True, "photos": False, "plans": False, "documents": False}
    assert calls == ["etapes"]


def test_the_steps_tab_is_the_default_one(office, site):
    with boxes.use([(_maker([]), ("etapes",))]):
        response = office.get(reverse("worksites:detail", args=[site.number]))
    assert f"Encadré {site.number}" in response.content.decode()


def test_a_function_is_registered_once_with_its_first_tabs():
    calls = []
    maker = _maker(calls)
    with boxes.use():
        boxes.register(maker, tabs=("etapes",))
        boxes.register(maker)
        assert [tabs for _, tabs in boxes._makers] == [("etapes",)]
