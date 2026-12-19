"""Rubriques à venir du menu final (D-144) : une page qui le dit, sans donnée, aux bons rôles.

Chaque rubrique du menu de la maquette figure dès maintenant ; tant que son lot n'est pas fait,
elle ouvre une page « Bientôt dans Fildeau ». Les pages du bureau restent refusées aux
intervenants, comme les autres écrans du bureau (contrôle côté serveur).
"""

from datetime import date

import pytest
from django.http import Http404
from django.test import RequestFactory
from django.urls import reverse
from django.utils.html import escape

from apps.core import views
from apps.core.sections import FOR_EVERYONE, SOON, section_of
from tests import factories

OFFICE_ONLY = sorted(set(SOON) - FOR_EVERYONE)


@pytest.mark.django_db
@pytest.mark.parametrize("slug", sorted(SOON))
def test_office_sees_each_coming_soon_page(login_client, bureau, slug):
    response = login_client(bureau).get(reverse(f"soon:{slug}"))
    assert response.status_code == 200
    page = response.content.decode()
    soon = SOON[slug]
    assert f'<h1 class="page-title {soon.icon}">{escape(soon.title)}</h1>' in page
    assert "Bientôt dans Fildeau" in page
    assert escape(soon.text) in page


@pytest.mark.django_db
@pytest.mark.parametrize("slug", OFFICE_ONLY)
def test_technician_is_refused_the_office_pages(login_client, technicien, slug):
    assert login_client(technicien).get(reverse(f"soon:{slug}")).status_code == 403


@pytest.mark.django_db
def test_technician_screens_lead_to_no_coming_soon_page(login_client, technicien):
    """Chantiers (lot F5) et groupes de discussion (lot F10) ont leur page : plus aucune rubrique
    « Bientôt » n'est ouverte au terrain, ni montrée dans son menu ou son accueil."""
    assert not FOR_EVERYONE
    page = login_client(technicien).get(reverse("home")).content.decode()
    for slug in SOON:
        assert f'href="{reverse(f"soon:{slug}")}"' not in page, slug


@pytest.mark.django_db
def test_coming_soon_page_shows_no_data(login_client, bureau, technicien):
    item = factories.planned(bureau, [technicien], date(2026, 12, 14))
    page = login_client(bureau).get(reverse("soon:tableaux")).content.decode()
    content = page[page.index('<main id="contenu"') :]
    assert item.number not in content
    assert item.location.building.street not in content


@pytest.mark.django_db
def test_a_page_is_only_served_by_its_own_view(bureau):
    request = RequestFactory().get("/")
    request.user = bureau
    with pytest.raises(Http404):
        views.coming_soon(request, slug="tableaux")
    with pytest.raises(Http404):
        views.coming_soon_office(request, slug="discussions")
    with pytest.raises(Http404):
        views.coming_soon_office(request, slug="inconnue")


class _Match:
    def __init__(self, view_name):
        self.view_name = view_name


@pytest.mark.parametrize(
    ("view_name", "section"),
    [
        ("home", "home"),
        ("interventions:list", "requests"),
        ("interventions:create", "requests"),
        ("planning:to_plan", "requests"),
        ("maintenance:list", "requests"),
        ("maintenance:detail", "requests"),
        ("directory:index", "requests"),
        ("billing:tracking", "interventions"),
        ("billing:to_invoice", "interventions"),
        ("interventions:detail", "interventions"),
        ("planning:week", "planning"),
        ("accounts:list", "employees"),
        ("accounts:detail", "employees"),
        ("staff:list", "employees"),
        ("staff:leave", "employees"),
        ("staff:employee_leave", "employees"),
        ("accounts:profile", "profile"),
        # « Mes congés » relève du profil ; les jours fériés, des paramètres (lot F4).
        ("staff:my_leave", "profile"),
        ("staff:my_leave_new", "profile"),
        ("staff:holidays", "settings"),
        ("staff:closure_add", "settings"),
        # Lot F6 (spec 015) : les heures du bureau dans « Employés », « Mes heures » dans
        # « Profil ».
        ("timesheets:week", "employees"),
        ("timesheets:person", "employees"),
        ("timesheets:mine", "profile"),
        ("worksites:list", "chantiers"),
        ("worksites:detail", "chantiers"),
        ("notifications:list", ""),
        ("notifications:devices", "profile"),
        ("notifications:settings", "settings"),
        ("soon:inconnue", ""),
        ("site_settings", "settings"),
        ("field:planning", "planning"),
        ("field:detail", "home"),
        ("inconnue", ""),
    ],
)
def test_section_of_marks_the_open_menu_entry(view_name, section):
    assert section_of(_Match(view_name)) == section


def test_pages_for_everyone_are_coming_soon_pages():
    """Une rubrique faite sort des deux listes ensemble (revue du plan F5) : sinon sa vue
    « bientôt » répondrait encore, pour personne."""
    assert set(SOON) >= FOR_EVERYONE
    assert "chantiers" not in SOON


def test_no_match_marks_nothing():
    assert section_of(None) == ""
