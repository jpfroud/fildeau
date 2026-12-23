"""Onglets des rubriques, recherche des listes et page « Employés » (D-144, D-140, D-141).

Les écrans sortis du menu restent à un clic, en onglets de leur rubrique, pour le bureau seul ;
chaque liste a sa recherche en tête et n'a plus la recherche générale de la barre du haut.
"""

from datetime import date

import pytest
from django.urls import resolve, reverse
from django.utils import timezone

from apps.core.templatetags.shell import section_tabs, tab_url
from apps.interventions import views as intervention_views
from apps.interventions.models import Absence
from tests import factories

pytestmark = pytest.mark.django_db


def _tabs(page: str) -> str:
    start = page.index('<nav class="tabs section-tabs"')
    return page[start : page.index("</nav>", start)]


@pytest.mark.parametrize(
    ("name", "label", "others"),
    [
        # Un seul onglet « À planifier » (décision 27, D-144) : l'ancienne liste « Demandes ».
        ("interventions:list", "À planifier", ("maintenance:list", "directory:index")),
        # Lot F14 (D-256) : « Entretiens » après « À planifier ».
        ("maintenance:list", "Entretiens", ("interventions:list", "directory:index")),
        ("directory:index", "Répertoire", ("interventions:list", "maintenance:list")),
        ("billing:tracking", "Suivi", ("billing:to_reschedule", "billing:to_invoice")),
        ("billing:to_reschedule", "À reprogrammer", ("billing:tracking", "billing:to_invoice")),
        ("billing:to_invoice", "À facturer", ("billing:tracking", "billing:to_reschedule")),
        # Lot F9 (spec 017) : articles, familles et mouvements du dépôt.
        ("stock:index", "Articles", ("stock:families", "stock:movements")),
        ("stock:families", "Familles", ("stock:index", "stock:movements")),
        ("stock:movements", "Mouvements", ("stock:index", "stock:families")),
    ],
)
def test_each_office_list_shows_the_tabs_of_its_section(login_client, bureau, name, label, others):
    tabs = _tabs(login_client(bureau).get(reverse(name)).content.decode())
    assert f'href="{reverse(name)}" aria-current="page">{label}</a>' in tabs
    for other in others:
        assert f'href="{reverse(other)}">' in tabs


def test_one_tab_for_what_is_left_to_plan(login_client, bureau):
    """« Demandes » et « À planifier » montraient les mêmes interventions : un seul onglet
    (décision 27, D-144), et l'ancienne adresse y renvoie avec sa recherche et sa page."""
    office = login_client(bureau)
    tabs = _tabs(office.get(reverse("interventions:list")).content.decode())
    assert tabs.count(">À planifier") == 1
    assert ">Demandes<" not in tabs
    assert reverse("planning:to_plan") not in tabs
    response = office.get(reverse("planning:to_plan"), {"q": "fuite", "page": "2"})
    assert response.status_code == 302
    assert response["Location"] == f"{reverse('interventions:list')}?q=fuite&page=2"
    bare = office.get(reverse("planning:to_plan"))
    assert bare["Location"] == reverse("interventions:list")


def test_settings_have_their_two_tabs(login_client, direction):
    tabs = _tabs(login_client(direction).get(reverse("working_hours")).content.decode())
    assert f'href="{reverse("working_hours")}" aria-current="page">Horaires</a>' in tabs
    assert f'href="{reverse("site_settings")}">Entreprise</a>' in tabs


@pytest.mark.parametrize(
    ("name", "opened", "counted", "section"),
    [
        ("working_hours", "Horaires", "réglages", "Paramètres"),
        ("tables:worksites", "Chantiers", "pages", "Tableaux"),
    ],
)
def test_more_than_five_pages_unfold_from_a_line_with_the_open_one(
    login_client, direction, name, opened, counted, section
):
    """I-22, D-406 : au téléphone, une ligne au nom de la page ouverte ; ailleurs, cachée. Les
    paramètres se comptent en réglages : « Horaires … 11 pages » se lisait comme si cette page en
    avait onze (D-615)."""
    page = login_client(direction).get(reverse(name)).content.decode()
    menu = page[page.index('<details class="section-menu">') : page.index("</nav>\n  </details>")]
    line = menu[: menu.index("</summary>")]
    links = menu.count("<a href=")
    assert f"Page ouverte : </span>{opened}<" in line and f"{links} {counted}" in line
    assert links > 5
    assert f'<nav class="tabs section-tabs" aria-label="{section}">' in menu


def test_five_pages_stay_in_view(login_client, direction):
    """R-10, D-406 : « Bons régie / Demandes » montre tous ses onglets, quatre depuis l'onglet
    unique « À planifier » (décision 27), sans ligne à déplier."""
    page = login_client(direction).get(reverse("directory:index")).content.decode()
    assert _tabs(page).count("<a href=") == 4
    assert "section-menu" not in page


def test_the_depot_settings_tab_comes_after_notifications(login_client, direction):
    """Lot F9 (spec 017, D-293) : « Dépôt » après « Notifications », ouvert sur sa page."""
    tabs = _tabs(login_client(direction).get(reverse("stock:settings")).content.decode())
    assert f'href="{reverse("stock:settings")}" aria-current="page">Dépôt</a>' in tabs
    assert tabs.index(f'href="{reverse("notifications:settings")}"') < tabs.index(
        f'href="{reverse("stock:settings")}"'
    )


def test_a_technician_never_gets_office_tabs(rf, technicien):
    request = rf.get(reverse("billing:to_invoice"))
    request.user = technicien
    request.resolver_match = resolve(reverse("billing:to_invoice"))
    assert section_tabs({"request": request}) == {"tabs": ()}


def test_lists_replace_the_general_search_by_their_own(login_client, bureau):
    office = login_client(bureau)
    assert 'class="top-search' in office.get(reverse("home")).content.decode()
    for name in ("interventions:list", "billing:to_reschedule", "billing:to_invoice"):
        page = office.get(reverse(name)).content.decode()
        assert 'class="top-search' not in page, name
        assert 'class="list-search list-search--bar i-search"' in page, name
    # Le répertoire a sa propre recherche : un seul repère « recherche » sur la page (axe).
    directory = office.get(reverse("directory:index")).content.decode()
    assert 'class="top-search' not in directory
    assert directory.count('role="search"') == 1


def test_request_list_search_keeps_the_matching_ones(login_client, bureau):
    wanted = factories.intervention(
        bureau, location_=factories.location(factories.building(street="Rue Cherchée"))
    )
    other = factories.intervention(bureau)
    page = login_client(bureau).get(reverse("interventions:list"), {"q": "cherchee"}).content
    page = page.decode()
    assert wanted.number in page
    assert other.number not in page
    assert 'value="cherchee"' in page
    assert "Résultats pour « cherchee »" in page


def test_search_without_result_says_so(login_client, bureau):
    factories.intervention(bureau)
    page = login_client(bureau).get(reverse("interventions:list"), {"q": "introuvable"})
    assert (
        "Aucune intervention à planifier ne correspond à « introuvable » ;" in page.content.decode()
    )


def test_pages_keep_the_search(login_client, bureau, monkeypatch):
    # Les numéros portent l'année du jour (« 2027-0001 » en janvier 2027) : on cherche cette
    # année, jamais une année écrite en dur.
    year = factories.intervention(bureau).number[:4]
    for _ in range(2):
        factories.intervention(bureau)
    monkeypatch.setattr(intervention_views, "PAGE_SIZE", 2)
    page = login_client(bureau).get(reverse("interventions:list"), {"q": year}).content
    assert f"?q={year}&amp;page=2" in page.decode()


# --- Employés (Direction) ------------------------------------------------------------------


def _row(page: str, name: str) -> str:
    start = page.index(name)
    return page[start : page.index("</li>", start)]


def test_employees_page_shows_who_is_away_today(login_client, direction, technicien, technicien_b):
    today = timezone.localdate()
    Absence.objects.create(
        worker=technicien,
        start_date=today,
        end_date=today,
        period="journee",
        reason="conge",
        created_by=direction,
    )
    Absence.objects.create(
        worker=technicien_b,
        start_date=date(2020, 1, 1),
        end_date=date(2020, 1, 2),
        period="journee",
        reason="conge",
        created_by=direction,
    )
    page = login_client(direction).get(reverse("staff:list")).content.decode()
    assert "<h1" in page and ">Employés</h1>" in page
    assert 'status status--warn">En congé aujourd&#x27;hui<' in _row(page, technicien.display_name)
    assert 'status status--ok">En poste<' in _row(page, technicien_b.display_name)
    for name in ("planning:month", "timesheets:week", "staff:leave", "planning:absences"):
        assert f'href="{reverse(name)}"' in page, name


def test_leave_wins_over_another_absence_the_same_day(login_client, direction, technicien):
    today = timezone.localdate()
    for period, reason in (("apres_midi", "conge"), ("matin", "formation")):
        Absence.objects.create(
            worker=technicien,
            start_date=today,
            end_date=today,
            period=period,
            reason=reason,
            created_by=direction,
        )
    page = login_client(direction).get(reverse("staff:list")).content.decode()
    assert 'status status--warn">En congé cet après-midi<' in _row(page, technicien.display_name)


def test_a_disabled_account_says_so(login_client, direction, technicien):
    technicien.is_active = False
    technicien.save()
    page = login_client(direction).get(reverse("staff:list")).content.decode()
    assert 'status status--off">Désactivé<' in _row(page, technicien.display_name)


def test_employees_search_by_name(login_client, direction, technicien, technicien_b):
    page = login_client(direction).get(reverse("staff:list"), {"q": "terr"}).content.decode()
    assert technicien.display_name in page
    assert technicien_b.display_name not in page


def test_a_page_links_to_a_tab_only_for_those_who_may_open_it(rf, bureau, direction, technicien):
    """Recette, P50-9 : une carte vide mène à « Import » sans nommer la route d'une autre app ;
    « Import » est à la Direction seule."""

    def link(user, section, label):
        request = rf.get("/")
        request.user = user
        return tab_url({"request": request}, section, label)

    assert link(direction, "tables", "Import") == reverse("tables:import")
    assert link(bureau, "tables", "Import") == ""
    assert link(bureau, "tables", "Chantiers") == reverse("tables:worksites")
    assert link(technicien, "tables", "Chantiers") == ""
    with pytest.raises(ValueError, match="unpack"):
        link(direction, "tables", "Onglet inconnu")
