"""Entrées du planning (lot L4b) : « Nouvelle intervention » et « À planifier » sur la semaine, le
mois et le jour (rang 3 du plan des manques ; N-F9, décision 30). Le jour règle l'écran unique
(spéc. 023) sur lui-même ; le technicien n'a pas ces vues."""

import pytest
from django.urls import reverse

from apps.interventions.availability import (
    ABSENT,
    AVAILABLE,
    CLOSED,
    NOTHING,
    DayHours,
    DayWork,
    Line,
    lines_for,
)

pytestmark = pytest.mark.django_db

VIEWS = ("planning:week", "planning:month", "planning:day")


@pytest.mark.parametrize("view", VIEWS)
def test_each_view_offers_a_new_intervention_and_the_requests_to_plan(login_client, bureau, view):
    page = login_client(bureau).get(reverse(view)).content.decode()
    # Dans la barre des vues, et sur la rangée de la date pour le téléphone et la tablette (R-118,
    # D-527, retouche 1 de look-c) : le mot court se voit, le nom entier se lit.
    create = reverse("interventions:create")
    for place in ("bar", "head"):
        assert f'<a class="button i-plus {place}-add" href="{create}' in page
    named = (
        '<span class="add-long">Nouvelle intervention</span>'
        '<span class="add-short" aria-hidden="true">Intervention</span></a>'
    )
    assert page.count(named) == 2
    # L'onglet unique « À planifier » (décision 27) : /a-planifier/ n'y renvoie que pour les
    # liens gardés.
    to_plan = reverse("interventions:list")
    assert f'<a class="button secondary to-plan" href="{to_plan}">À planifier' in page
    # Aucun commentaire de gabarit écrit dans la page.
    assert "{#" not in page and "comment %}" not in page


def test_the_day_view_opens_the_new_intervention_on_its_day(login_client, bureau):
    page = login_client(bureau).get(reverse("planning:day"), {"jour": "2026-12-23"})
    link = f'href="{reverse("interventions:create")}?jour=2026-12-23"'
    assert page.content.decode().count(link) == 2  # la barre des vues et la rangée de la date


@pytest.mark.parametrize("view", VIEWS)
def test_the_date_row_holds_both_new_buttons(login_client, bureau, view):
    """Retouches 1 et 2 de look-c : « Nouvelle intervention » et « Nouveau rendez-vous » sur la
    rangée de la date, dans les trois vues ; « Nouveau rendez-vous » n'est plus dans la barre des
    vues (seul sur une deuxième ligne de 1024 à 1500 px) ; le titre « Planning » se lit toujours."""
    page = login_client(bureau).get(reverse(view)).content.decode()
    head = page[page.index('<div class="week-head">') :]
    head = head[: head.index('<div class="planning-adds">')]
    adds = page[page.index('<div class="planning-adds">') :]
    adds = adds[: adds.index("</div>")]
    assert '<a class="button i-plus head-add" href="' in adds
    assert (
        '<span class="add-long">Nouveau rendez-vous</span>'
        '<span class="add-short" aria-hidden="true">Rendez-vous</span></a>'
    ) in adds
    assert 'class="week-nav"' in head
    bar = page[page.index('<div class="planning-bar">') :]
    bar = bar[: bar.index("</div>")]
    assert "meeting-add" not in bar and "rendez-vous" not in bar
    assert '<h1 class="i-calendar planning-title">Planning</h1>' in page


@pytest.mark.parametrize("view", VIEWS)
def test_a_technician_has_no_office_planning(login_client, technicien, view):
    assert login_client(technicien).get(reverse(view)).status_code == 403


def test_an_empty_half_day_of_the_week_opens_a_new_intervention_for_that_person(
    login_client, bureau, technicien
):
    office = login_client(bureau)
    page = office.get(reverse("planning:week"), {"semaine": "2026-12-21"}).content.decode()
    create = reverse("interventions:create")
    start = f'<a href="{create}?jour=2026-12-21&amp;personne={technicien.pk}&amp;moment='
    assert '<ol class="slots" aria-hidden="true">' in page
    assert f'{start}matin" tabindex="-1"' in page
    assert f'{start}apres_midi" tabindex="-1"' in page
    assert "lundi 21.12.2026, après-midi" in page
    # Le planning des équipes du tableau de bord n'ouvre rien d'une case vide.
    assert 'class="slots"' not in office.get("/").content.decode()


def test_a_free_person_of_the_day_has_a_new_intervention_button(login_client, bureau, technicien):
    page = login_client(bureau).get(reverse("planning:day"), {"jour": "2026-12-23"})
    create = reverse("interventions:create")
    assert (
        f'<a class="free-add i-plus" href="{create}?jour=2026-12-23&amp;personne={technicien.pk}"'
        in page.content.decode()
    )


def test_each_free_range_has_its_own_new_intervention():
    """Recette R24-4 (D-630) : un « + » par plage libre, qui ouvre cette plage."""
    lines = lines_for(
        absences=[],
        works=[DayWork("2026-0001", "heure", 8 * 60, 10 * 60)],
        hours=DayHours((7 * 60 + 30, 12 * 60), (13 * 60, 17 * 60)),
        tracked=True,
    )
    work, free = lines
    assert free.kind == AVAILABLE and free.plannable
    # La première plage du texte « Disponible 07:30–08:00, 10:00–12:00, 13:00–17:00 ».
    assert free.text.startswith("Disponible 07:30–08:00, 10:00–12:00")
    assert free.spans == [("07:30", "08:00"), ("10:00", "12:00"), ("13:00", "17:00")]
    assert not work.plannable
    assert Line(NOTHING, "Rien de planifié").plannable
    assert not Line(ABSENT, "Absent").plannable and not Line(CLOSED, "Fermé · Noël").plannable


def test_a_day_of_the_month_offers_a_new_intervention_on_that_day(login_client, bureau):
    page = login_client(bureau).get(reverse("planning:month"), {"mois": "2026-12"}).content.decode()
    create = reverse("interventions:create")
    assert f'<a class="day-add i-plus" href="{create}?jour=2026-12-10" tabindex="-1"' in page
    # Un jour d'un autre mois (le lundi 30 novembre en tête de grille) n'en a pas.
    assert f"{create}?jour=2026-11-30" not in page
