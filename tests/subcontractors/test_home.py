"""Accueil du sous-traitant (spec 018, T046 ; R9, FR-016, maquette s1-07).

Ses deux chiffres (« Chantier », « Pas terminées »), « Aujourd'hui » et « À venir » avec les
mêmes étapes et la même répartition que l'accueil d'un technicien de la même équipe, ses étapes
en retard, des cartes qui mènent à l'étape sur la fiche du chantier, un « Accès rapide » réduit
à ses deux rubriques ; aucune lecture des interventions ; chaque lien mène à une route de la
liste fermée. Données fictives.
"""

import re
from datetime import timedelta
from urllib.parse import urlsplit

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import resolve, reverse

from apps.interventions import planning
from apps.subcontractors.models import WorksiteGroup
from apps.subcontractors.scope import OPEN_TO_SUBCONTRACTORS
from apps.worksites import services as worksite_services
from tests import factories, pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = (2026, 12, 21)
LATE_HINT = "Étape en retard : annoncez sa fin sur la fiche du chantier, ou prévenez le bureau."


@pytest.fixture
def day(geneva):
    """Lundi 21 décembre 2026, 10 h à Genève : un jour ouvré, sans calendrier de l'entreprise."""
    geneva.set(*MONDAY, 10)
    return make.today()


@pytest.fixture
def steps(day, bureau, technicien, subcontractor):
    """Une étape du jour, une à venir et une en retard, pour lui et un technicien."""
    site = make.worksite(bureau, name="Villa Une")
    team = [technicien, subcontractor]
    return {
        "late": make.step(
            site,
            bureau,
            label="Démolition",
            start=day - timedelta(days=7),
            end=day - timedelta(days=3),
            team=team,
        ),
        "today": make.step(site, bureau, label="Carrelage", start=day, end=day, team=team),
        "coming": make.step(
            site,
            bureau,
            label="Faïence",
            start=day + timedelta(days=2),
            end=day + timedelta(days=3),
            team=team,
        ),
    }


@pytest.fixture
def client(day, login_client, subcontractor):
    return login_client(subcontractor)


def home(client, **params) -> str:
    response = client.get(reverse("subcontractors:home"), params)
    assert response.status_code == 200
    return response.content.decode()


def keys(cards) -> list[int]:
    return [card.span.key for card in cards]


def test_the_same_steps_and_split_as_a_technician_of_the_team(
    day, technicien, subcontractor, steps
):
    his = planning.site_lists(subcontractor, today=day)
    theirs = planning.worker_lists(technicien, today=day)
    assert keys(his.sites_today) == keys(theirs.sites_today) == [steps["today"].pk]
    assert keys(his.sites_late) == keys(theirs.sites_late) == [steps["late"].pk]
    assert keys(his.coming) == keys(theirs.coming) == [steps["coming"].pk]
    assert (his.today, his.upcoming, his.late) == ([], [], [])
    assert (his.site_count, his.late_count) == (1, 1)


def test_greeting_figures_and_today(client, subcontractor, steps):
    page = home(client)
    assert "Bonjour Sam" in page
    assert '<p class="page-date">Lundi 21 décembre 2026</p>' in page  # en toutes lettres (D-604)
    figure = pages.as_read(page).replace("&#x27;", "'")
    assert '<span class="count">1</span> <span class="label">Chantier aujourd\'hui</span>' in figure
    # Relecture iOS du groupe 2, R-19 (D-539) : ce que le chiffre compte, et deux tuiles sur
    # toute la largeur, en haut comme dans « Accès rapide ».
    late = r'<span class="count">1</span> <span class="label">Étape en retard</span>'
    assert re.search(late, page)
    assert "Pas terminées" not in page
    assert '<ul class="mini-tiles mini-tiles--fit"' in page
    assert '<ul class="quick-grid quick-grid--fit">' in page
    for absent in ('<span class="label">Interventions</span>', "Heures du jour", "Démarrer"):
        assert absent not in page
    today = page.split('id="pas-terminees"')[0]
    assert "Villa Une – Carrelage" in today and "Faïence" not in today
    late = page.split('id="pas-terminees"')[1]
    assert LATE_HINT in late.replace("&nbsp;", " ") and "Villa Une – Démolition" in late
    assert "En retard" in late


def test_coming_steps_and_the_card_link_to_the_step(client, steps):
    page = home(client, vue="a-venir")
    assert "Villa Une – Faïence" in page and "Carrelage" not in page
    site = steps["coming"].worksite
    url = reverse("worksites:detail", args=[site.number])
    assert f'href="{url}#etape-{steps["coming"].pk}"' in page
    assert site.building.street_line in page


def test_quick_access_has_his_two_sections_with_the_unread_badge(
    client, technicien, subcontractor, steps
):
    group = WorksiteGroup.objects.get(worksite=steps["today"].worksite).group
    factories.chat_message(group, technicien, text="Bonjour à l'équipe")
    page = home(client)
    quick = page.split('id="acces-rapide"')[1].split("</section>")[0]
    targets = re.findall(r'href="([^"]+)"', quick)
    assert targets == [reverse("worksites:list"), reverse("chat:groups")]
    assert 'class="quick-badge"' in quick and ">1<" in quick


def test_no_step_shows_the_absence_message(client):
    page = home(client)
    assert "Aucun chantier pour l'instant : le bureau vous ajoutera à une étape." in page.replace(
        "&#x27;", "'"
    )
    assert 'id="pas-terminees"' not in page


def test_a_later_step_is_not_an_absence(client, bureau, subcontractor, day):
    site = make.worksite(bureau, name="Villa Deux")
    make.step(site, bureau, label="Toiture", start=day + timedelta(days=60), team=[subcontractor])
    page = home(client).replace("&#x27;", "'")
    assert "Aucun chantier pour l'instant" not in page
    assert "Rien de prévu aujourd'hui." in page


def test_the_same_page_on_a_wide_screen(client, steps):
    """Pas de tableau de bord : la même page, quel que soit l'écran (aucune variante)."""
    page = home(client)
    assert "dash-planning" not in page and "Planning des équipes" not in page


def test_no_read_of_the_interventions_and_bounded_reads(client, bureau, subcontractor, steps, day):
    def reads() -> list[str]:
        home(client)
        with CaptureQueriesContext(connection) as queries:
            home(client)
        return [query["sql"] for query in queries]

    first = reads()
    assert not any("interventions_intervention" in sql for sql in first)
    site = make.worksite(bureau, name="Villa Trois")
    for number in range(4):
        make.step(site, bureau, label=f"Étape {number}", start=day, team=[subcontractor])
    assert len(reads()) == len(first)


def test_every_link_and_form_leads_to_the_closed_list(client, steps):
    for params in ({}, {"vue": "a-venir"}):
        page = home(client, **params)
        targets = re.findall(r'\s(?:href|action|hx-get|hx-post)="([^"#][^"]*)"', page)
        assert targets
        for target in targets:
            parts = urlsplit(target.replace("&amp;", "&"))
            if parts.scheme or parts.path.startswith("/static/"):
                continue
            name = resolve(parts.path).view_name
            # « / » : l'intergiciel le mène à son accueil (scope.py).
            assert name in OPEN_TO_SUBCONTRACTORS or name == "home", target


# --- Menus et profil (T047 ; FR-017) -----------------------------------------------------------


def test_his_menu_and_tabs_without_search(client):
    page = home(client)
    nav = page.split('id="site-nav"')[1].split("</nav>")[0]
    labels = re.findall(r'class="nav-link[^"]*"[^>]*>(?:<span class="nav-text">)?([^<]+)', nav)
    assert labels == ["Accueil", "Chantiers", "Groupes de discussion"]
    tabs = page.split('class="tabbar"')[1].split("</nav>")[0]
    assert re.findall(r'class="tab [^"]*"[^>]*>([^<]+)<', tabs) == [
        "Accueil",
        "Chantiers",
        "Groupes",
        "Profil",
    ]
    assert 'class="search-link' not in page and 'type="search"' not in page


def test_his_profile_shows_his_company_and_access_end(client, subcontractor, firm):
    page = pages.as_read(client.get(reverse("accounts:profile")).content.decode())
    assert subcontractor.display_name in page
    assert f"Sous-traitant · {firm.name}" in page
    assert f"Accès jusqu'au {subcontractor.access_ends_on:%d.%m.%Y}" in page
    for absent in ("Mes congés", "Mes heures", reverse("staff:my_leave")):
        assert absent not in page
    for name in ("accounts:password_change", "accounts:two_factor", "notifications:devices"):
        assert f'href="{reverse(name)}"' in page


def test_his_steps_of_the_day_follow_the_order_of_the_day_with_their_moment(
    day, client, bureau, technicien, subcontractor
):
    """Spec 024 (R7, FR-012) : à l'accueil du sous-traitant, ses seules étapes du jour, dans
    l'ordre de la journée (« Toute la journée » d'abord), leur moment écrit."""
    site = make.worksite(bureau, name="Villa Deux")
    worksite_services.add_step(
        site,
        actor=bureau,
        label="Faïence tardive",
        start_date=day,
        end_date=day,
        team=[subcontractor],
        slot="apres_midi",
    )
    make.step(site, bureau, label="Chape du jour", start=day, end=day, team=[subcontractor])
    make.step(site, bureau, label="Étape voisine", start=day, end=day, team=[technicien])
    page = home(client)
    assert page.index("Chape du jour") < page.index("Faïence tardive")
    # Le moment après son « · », écrit ou dessiné (D-407) : la page comme on la lit.
    shown = re.sub(r"<[^>]+>", "", pages.as_read(page))
    assert "· Après-midi" in shown and "Étape voisine" not in page
