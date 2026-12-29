"""Rubriques à venir du menu final (D-144) : une page qui le dit, sans donnée, aux bons rôles.

Chaque rubrique du menu de la maquette y figure ; tant que son lot n'est pas fait, elle ouvre une
page « Bientôt dans Fildeau ». Depuis le lot F15 (spec 021, « Tableaux »), chaque rubrique a sa
page : la liste est vide, et la page reste prête pour une rubrique à venir (servie ici à une
adresse d'essai, tests/core/soon_urls.py). Les pages du bureau restent refusées aux intervenants,
comme les autres écrans du bureau (contrôle côté serveur).
"""

from datetime import date

import pytest
from django.http import Http404
from django.test import RequestFactory
from django.urls import reverse
from django.utils.html import escape

from apps.core import sections, views
from apps.core.sections import FOR_EVERYONE, SOON, Soon, section_of
from tests import factories

TRIAL = Soon("Essai", "i-chart", "Une rubrique d'essai, pour plus tard.", "")


@pytest.fixture
def trial_page(monkeypatch):
    """Une rubrique à venir d'essai, servie à /essai-bientot/ (bureau seulement)."""
    monkeypatch.setitem(sections.SOON, "essai", TRIAL)
    return "/essai-bientot/"


def test_every_menu_section_has_its_own_page():
    """Lot F15 : « Tableaux » était la dernière page « bientôt » ; la rubrique garde son adresse."""
    assert SOON == {}
    assert not FOR_EVERYONE
    assert reverse("tables:index") == "/tableaux/"


@pytest.mark.django_db
@pytest.mark.urls("tests.core.soon_urls")
def test_office_sees_a_coming_soon_page(login_client, bureau, trial_page):
    response = login_client(bureau).get(trial_page)
    assert response.status_code == 200
    page = response.content.decode()
    assert f'<h1 class="page-title {TRIAL.icon}">{escape(TRIAL.title)}</h1>' in page
    assert "Bientôt dans Fildeau" in page
    assert escape(TRIAL.text) in page


@pytest.mark.django_db
@pytest.mark.urls("tests.core.soon_urls")
def test_technician_is_refused_the_office_pages(login_client, technicien, trial_page):
    assert login_client(technicien).get(trial_page).status_code == 403


@pytest.mark.django_db
def test_technician_screens_lead_to_no_coming_soon_page(login_client, technicien):
    """Chantiers (lot F5) et groupes de discussion (lot F10) ont leur page : plus aucune rubrique
    « Bientôt » n'est ouverte au terrain, ni montrée dans son menu ou son accueil."""
    page = login_client(technicien).get(reverse("home")).content.decode()
    assert "Bientôt dans Fildeau" not in page
    assert f'href="{reverse("tables:index")}"' not in page


@pytest.mark.django_db
@pytest.mark.urls("tests.core.soon_urls")
def test_coming_soon_page_shows_no_data(login_client, bureau, technicien, trial_page):
    item = factories.planned(bureau, [technicien], date(2026, 12, 14))
    page = login_client(bureau).get(trial_page).content.decode()
    content = page[page.index('<main id="contenu"') :]
    assert item.number not in content
    assert item.location.building.street not in content


@pytest.mark.django_db
@pytest.mark.usefixtures("trial_page")
def test_a_page_is_only_served_by_its_own_view(bureau):
    request = RequestFactory().get("/")
    request.user = bureau
    with pytest.raises(Http404):
        views.coming_soon(request, slug="essai")
    with pytest.raises(Http404):
        views.coming_soon_office(request, slug="tableaux")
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
        # E-G15 (D-394) : sa double authentification allume « Profil », pas « Employés ».
        ("accounts:two_factor", "profile"),
        ("accounts:two_factor_replace", "profile"),
        ("accounts:two_factor_recovery_codes", "profile"),
        ("accounts:two_factor_reset", "employees"),
        # « Mes congés » relève du profil ; les jours fériés, des paramètres (lot F4).
        ("staff:my_leave", "profile"),
        ("staff:my_leave_new", "profile"),
        # Lot L6 : ses documents dans « Profil », ceux d'un employé dans « Employés ».
        ("staff:my_documents", "profile"),
        ("staff:my_document_file", "profile"),
        ("staff:documents", "employees"),
        ("staff:document_remove", "employees"),
        # D-864 : pareil pour les fiches de salaire.
        ("staff:my_payslips", "profile"),
        ("staff:my_payslip_file", "profile"),
        ("staff:payslips", "employees"),
        ("staff:payslip_remove", "employees"),
        # D-868 : le départ d'un employé.
        ("staff:departure", "employees"),
        ("staff:reinstate", "employees"),
        ("staff:holidays", "settings"),
        ("staff:closure_add", "settings"),
        # Lot F6 (spec 015) : les heures du bureau dans « Employés », « Mes heures » dans
        # « Profil ».
        ("timesheets:week", "employees"),
        ("timesheets:person", "employees"),
        ("timesheets:mine", "profile"),
        ("worksites:list", "chantiers"),
        ("worksites:detail", "chantiers"),
        # Lot F15 (spec 021) : les tableaux, leurs exports, les statistiques et l'import.
        ("tables:index", "tables"),
        ("tables:worksites", "tables"),
        ("tables:export", "tables"),
        ("tables:stats", "tables"),
        ("tables:import", "tables"),
        ("notifications:list", ""),
        ("notifications:devices", "profile"),
        ("notifications:settings", "settings"),
        ("soon:inconnue", ""),
        ("soon:tableaux", ""),
        ("site_settings", "settings"),
        # Lot F13 (spec 022) : chaque page de bexio reste dans la rubrique d'où elle s'ouvre.
        ("bexio:settings", "settings"),
        ("bexio:articles", "settings"),
        ("bexio:contact_search", "requests"),
        ("bexio:contact_create", "requests"),
        ("bexio:intervention_draft", "interventions"),
        ("bexio:worksite_draft", "interventions"),
        ("field:planning", "planning"),
        ("field:detail", "home"),
        # T-A21 : sa double authentification sous « Profil » ; la remise à zéro du compte d'un
        # autre ne bouge pas.
        ("accounts:two_factor", "profile"),
        ("accounts:two_factor_replace", "profile"),
        ("accounts:two_factor_recovery_codes", "profile"),
        ("accounts:two_factor_reset", "employees"),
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
    assert "tableaux" not in SOON


def test_no_match_marks_nothing():
    assert section_of(None) == ""
