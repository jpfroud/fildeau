"""Entrées du planning (lot L4b) : « Nouvelle intervention » et « À planifier » sur la semaine, le
mois et le jour (rang 3 du plan des manques ; N-F9, décision 30). Le jour règle l'écran unique
(spéc. 023) sur lui-même ; le technicien n'a pas ces vues."""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db

VIEWS = ("planning:week", "planning:month", "planning:day")


@pytest.mark.parametrize("view", VIEWS)
def test_each_view_offers_a_new_intervention_and_the_requests_to_plan(login_client, bureau, view):
    page = login_client(bureau).get(reverse(view)).content.decode()
    assert f'<a class="button i-plus" href="{reverse("interventions:create")}' in page
    assert ">Nouvelle intervention</a>" in page
    assert f'<a class="button secondary" href="{reverse("planning:to_plan")}">À planifier' in page
    # Aucun commentaire de gabarit écrit dans la page.
    assert "{#" not in page and "comment %}" not in page


def test_the_day_view_opens_the_new_intervention_on_its_day(login_client, bureau):
    page = login_client(bureau).get(reverse("planning:day"), {"jour": "2026-12-23"})
    assert f'href="{reverse("interventions:create")}?jour=2026-12-23"' in page.content.decode()


@pytest.mark.parametrize("view", VIEWS)
def test_a_technician_has_no_office_planning(login_client, technicien, view):
    assert login_client(technicien).get(reverse(view)).status_code == 403


def test_an_empty_day_of_the_week_opens_a_new_intervention_for_that_person(
    login_client, bureau, technicien
):
    office = login_client(bureau)
    page = office.get(reverse("planning:week"), {"semaine": "2026-12-21"}).content.decode()
    create = reverse("interventions:create")
    assert '<ol class="slots" aria-hidden="true">' in page
    assert f'<a href="{create}?jour=2026-12-21&amp;personne={technicien.pk}" tabindex="-1"' in page
    # Le planning des équipes du tableau de bord n'ouvre rien d'une case vide.
    assert 'class="slots"' not in office.get("/").content.decode()
