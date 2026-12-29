"""Enveloppe de l'application (look « Noir Premium », D-081 à D-084) : menu, onglets, compte.

Le menu et les onglets suivent le rôle : un intervenant ne voit jamais les écrans du bureau,
ni prix, ni facturation, ni « à facturer » (contrôlé aussi côté serveur, ailleurs).
"""

import re
from datetime import datetime, timedelta

import pytest
from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from apps.core.templatetags.shell import day_and_time
from apps.interventions.context_processors import shell
from tests import factories, files, pages

OFFICE_LINKS = (
    "intake:inbox",
    "intake:upload",
    "interventions:list",
    "planning:to_plan",
    "planning:month",
    "billing:to_reschedule",
    "billing:to_invoice",
    "billing:tracking",
    "directory:index",
)
DIRECTION_LINKS = ("site_settings",)
# Menu final (maquette du menu, D-144) : rubriques et libellés dans l'ordre de la maquette ;
# « Employés » mène à la page des employés pour tout le bureau (lot F4, D-180).
OFFICE_MENU = (
    ("home", "Tableau de bord"),
    ("intake:inbox", "Bons régie&nbsp;/ Demandes"),  # la barre oblique jamais seule à la ligne
    ("billing:tracking", "Interventions"),
    ("worksites:list", "Chantiers"),
    ("planning:month", "Planning"),
    ("staff:list", "Employés"),
    ("documents:list", "Documents"),  # lot F8 (FR-001) : icône dossier, après « Employés »
    ("stock:index", "Dépôt"),  # lot F9 (spec 017) : après « Documents »
    ("fleet:map", "Géolocalisation"),  # lot F12 (spec 019) : à l'adresse de la page « bientôt »
    ("fleet:vehicles", "Véhicules"),  # retour du client (D-866)
    ("chat:groups", "Groupes de discussion"),
    ("tables:index", "Tableaux"),  # lot F15 (spec 021) : à l'adresse de la page « bientôt »
)
# Contrat de non-régression du lot F12 (revue R8) : le menu de chaque rôle, icône et adresse, dans
# l'ordre ; la rubrique « Géolocalisation » garde son adresse (/geolocalisation/) et n'apparaît
# jamais au technicien.
MENU_BY_ROLE = {
    "technicien": [
        ("i-home", "/"),
        ("i-calendar", "/mes-interventions/"),
        ("i-helmet", "/chantiers/"),
        ("i-folder", "/documents/"),
        ("i-box", "/depot/pris/"),
        ("i-chat", "/discussions/"),
    ],
    "bureau": [
        ("i-home", "/"),
        ("i-clipboard", "/bons/"),
        ("i-wrench", "/suivi/"),
        ("i-helmet", "/chantiers/"),
        ("i-calendar", "/planning/mois/"),
        ("i-users", "/employes/"),
        ("i-folder", "/documents/"),
        ("i-box", "/depot/"),
        ("i-pin", "/geolocalisation/"),
        ("i-van", "/geolocalisation/vehicules/"),
        ("i-chat", "/discussions/"),
        ("i-chart", "/tableaux/"),
    ],
}
MENU_BY_ROLE["direction"] = [*MENU_BY_ROLE["bureau"], ("i-gear", "/reglages/")]
# Écrans du bureau rangés en onglets dans leur rubrique : plus dans le menu.
TABBED_LINKS = (
    "planning:to_plan",
    "maintenance:list",
    "billing:to_reschedule",
    "billing:to_invoice",
    "directory:index",
)


def _block(page, opening, closing):
    match = re.search(rf"{re.escape(opening)}.*?{re.escape(closing)}", page, re.S)
    assert match, opening
    return match.group(0)


def _nav(page):
    return _block(page, '<nav id="site-nav"', "</nav>")


def _tabbar(page):
    return _block(page, '<nav class="tabbar"', "</nav>")


def _hrefs(block):
    return set(re.findall(r'href="([^"]+)"', block))


@pytest.mark.django_db
def test_technician_menu_has_only_his_screens(login_client, technicien):
    page = login_client(technicien).get(reverse("home")).content.decode()
    nav, tabs = _nav(page), _tabbar(page)
    # Lot F8 (FR-001, D-284) : « Documents » après « Chantiers », en lecture seule.
    assert _hrefs(nav) == {
        reverse("home"),
        reverse("field:planning"),
        reverse("worksites:list"),
        reverse("documents:list"),
        reverse("stock:take"),
        reverse("chat:groups"),
    }
    # Quatre onglets comme la fiche de la maquette (s1-08, D-145) : « Chantiers » mène à la
    # liste de ses chantiers (lot F5).
    assert _hrefs(tabs) == {
        reverse("home"),
        reverse("field:planning"),
        reverse("worksites:list"),
        reverse("accounts:profile"),
    }
    office_only = (
        "staff:list",
        "staff:leave",
        "accounts:list",
        "fleet:map",
        "fleet:vehicles",
        "tables:index",
        "timesheets:week",
    )
    for name in OFFICE_LINKS + DIRECTION_LINKS + office_only:
        assert f'href="{reverse(name)}"' not in page, name
        assert f'action="{reverse(name)}"' not in page, name
    pages.assert_absent(page, ("facturer", "Facturation", "Suivi", "Tableau de bord", "nav-badge"))
    assert "top-search" not in page and "new-request" not in page


@pytest.mark.django_db
@pytest.mark.parametrize("role", MENU_BY_ROLE)
def test_menu_of_each_role_is_unchanged(role, request, login_client):
    user = request.getfixturevalue(role)
    nav = _nav(login_client(user).get(reverse("home")).content.decode())
    links = re.findall(r'<a class="nav-link (?:nav-link--two )?(i-[\w-]+)" href="([^"]+)"', nav)
    assert links == MENU_BY_ROLE[role]
    assert ("Géolocalisation" in nav) is (role != "technicien")
    assert ("Véhicules" in nav) is (role != "technicien")


@pytest.mark.django_db
def test_office_menu_follows_the_final_menu_order(login_client, bureau):
    page = login_client(bureau).get(reverse("home")).content.decode()
    nav = _nav(page)
    positions = [nav.index(f'href="{reverse(name)}"') for name, _ in OFFICE_MENU]
    assert positions == sorted(positions)
    labels = [nav.index(f">{label}<") for _, label in OFFICE_MENU]
    assert labels == sorted(labels)
    for name in DIRECTION_LINKS + TABBED_LINKS:
        assert f'href="{reverse(name)}"' not in nav, name
    assert reverse("field:planning") not in nav
    # Plus de « Nouvelle intervention » dans la barre du haut : le bouton est sur la liste.
    assert "new-request" not in _block(page, '<nav class="topbar"', "</details>")
    assert _hrefs(_tabbar(page)) == {
        reverse("home"),
        reverse("interventions:list"),
        reverse("planning:month"),
        reverse("accounts:profile"),
    }


@pytest.mark.django_db
def test_direction_menu_adds_the_settings(login_client, direction):
    nav = _nav(login_client(direction).get(reverse("home")).content.decode())
    menu = [name for name, _ in OFFICE_MENU]
    positions = [nav.index(f'href="{reverse(name)}"') for name in [*menu, "site_settings"]]
    assert positions == sorted(positions)
    # L'ancienne liste des comptes renvoie vers « Employés » : le menu n'y mène plus.
    assert f'href="{reverse("accounts:list")}"' not in nav
    assert ">Employés<" in nav and ">Paramètres<" in nav


@pytest.mark.django_db
def test_office_field_worker_also_sees_his_planning(login_client, make_user):
    user = make_user("bureau.terrain", role="bureau", is_field_worker=True)
    nav = _nav(login_client(user).get(reverse("home")).content.decode())
    assert f'href="{reverse("field:planning")}"' in nav
    assert f'href="{reverse("intake:inbox")}"' in nav


@pytest.mark.django_db
def test_current_section_is_marked(login_client, bureau):
    page = login_client(bureau).get(reverse("interventions:create")).content.decode()
    marked = r'<a class="(?:nav-link|tab) [^"]+" href="([^"]+)" aria-current="page"'
    current = re.findall(marked, page)
    # Menu : « Bons régie / Demandes » ouvre les bons reçus (spec 009) ; barre du téléphone :
    # « Demandes ».
    assert current == [reverse("intake:inbox"), reverse("interventions:list")]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("left", "marked"),
    [
        ("billing:tracking", "billing:tracking"),
        ("billing:to_invoice", "billing:tracking"),
        ("interventions:list", "intake:inbox"),
        ("planning:week", "planning:month"),
        ("home", "home"),
    ],
)
def test_a_new_intervention_keeps_the_menu_where_one_was(login_client, bureau, left, marked):
    """Recette, R05-11 : ouverte depuis « Suivi », « Nouvelle intervention » allumait « Bons
    régie / Demandes » ; le menu reste sur la rubrique où « ‹ » ramène."""
    client = login_client(bureau)
    client.get(reverse(left))
    nav = _nav(client.get(reverse("interventions:create")).content.decode())
    found = re.findall(r'<a class="nav-link [^"]+" href="([^"]+)" aria-current="page"', nav)
    assert found == [reverse(marked)]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("names", "tab"),
    [
        (
            (
                "intake:inbox",
                "interventions:list",
                "maintenance:list",
                "directory:index",
            ),
            "interventions:list",
        ),
        (
            ("planning:month", "planning:week", "planning:day", "planning:absences"),
            "planning:month",
        ),
        (("billing:tracking", "worksites:list", "documents:list"), None),
    ],
)
def test_the_bottom_tab_of_the_office_follows_its_section(login_client, bureau, names, tab):
    """R-129 : « À planifier » s'allume sur toute sa rubrique, comme le menu (D-145) ; une rubrique
    sans onglet n'en allume aucun."""
    client = login_client(bureau)
    for name in names:
        tabs = _tabbar(client.get(reverse(name)).content.decode())
        marked = re.findall(r'<a class="tab [^"]+" href="([^"]+)" aria-current="page"', tabs)
        assert marked == ([reverse(tab)] if tab else []), name


@pytest.mark.django_db
def test_menu_badge_counts_orders_to_process(login_client, bureau):
    """Pastille du menu : bons à traiter (FR-028, spec 009) ; les traités ne comptent pas."""
    client = login_client(bureau)
    assert "nav-badge" not in _nav(client.get(reverse("home")).content.decode())
    factories.received_order()
    factories.received_order()
    factories.received_order(status="sans_suite", dismiss_reason="Publicité")
    nav = _nav(client.get(reverse("home")).content.decode())
    badge = _block(nav, '<span class="nav-badge">', "</span></span>")
    assert re.sub(r"<[^>]+>", "", badge) == "(2 à traiter)"


@pytest.mark.django_db
def test_section_tabs_show_their_counts(login_client, bureau):
    """Onglets « Bons reçus » et « À planifier » avec leur nombre (FR-028) ; 0 n'est pas montré."""
    client = login_client(bureau)
    tabs = _block(
        client.get(reverse("interventions:list")).content.decode(), '<nav class="tabs', "</nav>"
    )
    assert ">Bons reçus<" in tabs and ">À planifier<" in tabs
    factories.intervention(bureau)
    factories.intervention(bureau)
    factories.received_order()
    page = client.get(reverse("interventions:list")).content.decode()
    tabs = _block(page, '<nav class="tabs', "</nav>")
    assert ">Bons reçus (1)<" in tabs and ">À planifier (2)<" in tabs


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("current", "title", "icon", "other"),
    [
        ("fleet:map", "Géolocalisation", "i-pin", "fleet:vehicles"),
        ("fleet:vehicles", "Véhicules", "i-van", "fleet:map"),
        ("fleet:vehicle_add", "Véhicules", "i-van", None),
    ],
)
def test_the_map_and_the_vehicles_have_their_own_entry(
    login_client, bureau, current, title, icon, other
):
    """D-866 : une rubrique chacune, sans onglet ; un lien de l'une à l'autre."""
    page = login_client(bureau).get(reverse(current)).content.decode()
    assert "section-tabs" not in page
    nav = _nav(page)
    opened = re.findall(r'<a class="nav-link (i-[\w-]+)"[^>]* aria-current="page">([^<]+)</a>', nav)
    assert opened == [(icon, title)]
    if other:
        assert f'<h1 class="page-title {icon}">{title}</h1>' in page
        body = page[page.index('<main id="contenu"') :]
        assert f'href="{reverse(other)}"' in body


@pytest.mark.django_db
def test_badge_is_lazy_and_only_for_the_office(bureau, technicien, django_assert_num_queries):
    request = RequestFactory().get("/")
    request.user = AnonymousUser()
    assert shell(request) == {}
    request.user = technicien
    assert shell(request) == {}
    request.user = bureau
    with django_assert_num_queries(0):
        context = shell(request)
    with django_assert_num_queries(1):
        assert int(str(context["nav_to_plan"])) == 0


@pytest.mark.django_db
def test_office_search_goes_to_the_global_search(login_client, bureau):
    """Lot F8 (FR-016, revue R6) : le champ de s1-13 mène à la recherche globale."""
    page = login_client(bureau).get(reverse("home")).content.decode()
    form = _block(page, '<form class="top-search', "</form>")
    assert f'action="{reverse("search")}"' in form
    assert 'name="q"' in form and 'method="get"' in form
    assert '<label class="visually-hidden" for="recherche-globale">' in form
    assert 'placeholder="Rechercher (intervention, chantier, document…)"' in form
    assert 'name="etat"' not in form
    # Téléphone : la loupe à côté de la cloche.
    assert f'<a class="search-link i-search" href="{reverse("search")}">' in page


@pytest.mark.django_db
def test_office_search_finds_an_invoiced_intervention(login_client, bureau):
    done = factories.intervention(bureau, description="Chauffe-eau d'essai")
    factories.force_status(done, "facturee")
    client = login_client(bureau)
    row = f'href="{reverse("interventions:detail", args=[done.number])}"'
    found = client.get(reverse("billing:tracking"), {"etat": "toutes", "q": done.number})
    assert row in found.content.decode()
    # Le nombre cherché reste écrit dans les filtres choisis (R-20), sans rangée.
    default = client.get(reverse("billing:tracking"), {"q": done.number})
    assert row not in default.content.decode()


@pytest.mark.django_db
def test_account_menu_offers_profile_password_and_logout(login_client, technicien):
    page = login_client(technicien).get(reverse("home")).content.decode()
    menu = _block(page, '<details class="account-menu">', "</details>")
    assert ">TT</span>" in menu
    assert "Tom Terrain" in menu
    for name in ("accounts:profile", "accounts:password_change", "accounts:logout"):
        assert reverse(name) in menu
    assert "Se déconnecter" in menu


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["direction", "bureau", "technicien"])
def test_profile_page_shows_the_account(role, request, login_client):
    user = request.getfixturevalue(role)
    response = login_client(user).get(reverse("accounts:profile"))
    assert response.status_code == 200
    page = response.content.decode()
    content = _block(page, '<main id="contenu"', "</main>")
    assert user.display_name in content
    assert user.get_role_display() in content
    assert reverse("accounts:password_change") in content
    assert f'action="{reverse("accounts:logout")}"' in content
    if role == "technicien":
        pages.assert_absent(page, ("facturer", "Facturation"))


@pytest.mark.django_db
def test_profile_page_needs_a_login(client):
    response = client.get(reverse("accounts:profile"))
    assert response.status_code == 302
    assert response.url.startswith(reverse("accounts:login"))


@pytest.mark.django_db
def test_logo_replaces_the_name_that_screen_readers_still_get(
    login_client, direction, bureau, settings, tmp_path
):
    settings.MEDIA_ROOT = tmp_path / "media"
    boss, office = login_client(direction), login_client(bureau)
    name = "Exemple Sanitaire SA"

    def header():
        page = office.get(reverse("home")).content.decode()
        return _block(page, '<header class="site-header">', "</header>")

    boss.post(reverse("site_settings"), {"company_name": name})
    mark = '<span class="brand-mark" aria-hidden="true"></span>'
    assert f'{mark}<span class="brand-name">{name}</span>' in header()
    boss.post(reverse("site_settings"), {"company_name": name, "logo": files.image("logo.png")})
    shown = header()
    assert '<img class="brand-logo"' in shown and 'alt=""' in shown
    assert f'<span class="brand-name visually-hidden">{name}</span>' in shown
    assert "brand-mark" not in shown


# --- Pages d'erreur dans le look (D-133) -------------------------------------------------------


def test_not_found_and_refused_pages_are_cards_in_the_shell(login_client, bureau, technicien):
    missing = login_client(bureau).get("/page-inexistante/")
    assert missing.status_code == 404
    page = missing.content.decode()
    assert "<h1>Page introuvable</h1>" in page
    assert 'class="card notice-card"' in page
    assert 'class="site-nav"' in page
    refused = login_client(technicien).get(reverse("billing:tracking"))
    assert refused.status_code == 403
    page = refused.content.decode()
    assert "<h1>Accès refusé</h1>" in page
    assert 'class="card notice-card"' in page


def test_server_error_page_renders_without_context():
    page = render_to_string("500.html")
    assert "<h1>Une erreur est survenue</h1>" in page
    assert 'rel="stylesheet"' in page
    assert 'class="page signed-out"' in page
    assert '<meta name="format-detection" content="telephone=no">' in page  # D-378


@pytest.mark.django_db
def test_planning_carries_a_neutral_badge_of_what_is_to_plan(login_client, bureau, technicien):
    """Lot F8 (D-282, FR-024) : « n à planifier » sur « Planning », absente à 0 ; le lien garde
    son nom, le nombre est lu en description."""
    client = login_client(bureau)
    assert "nav-a-planifier" not in client.get(reverse("home")).content.decode()
    for _ in range(2):
        factories.intervention(bureau)
    nav = _nav(client.get(reverse("home")).content.decode())
    assert (
        'aria-describedby="nav-a-planifier"><span class="nav-text">Planning</span>'
        '<span class="nav-badge nav-badge--neutral" aria-hidden="true">2</span></a>'
    ) in nav
    assert '<span id="nav-a-planifier" class="visually-hidden">2 à planifier</span>' in nav
    assert "nav-a-planifier" not in login_client(technicien).get(reverse("home")).content.decode()


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["technicien", "bureau"])
def test_the_documents_section_is_in_the_menu_and_marked_open(role, request, login_client):
    """Lot F8 (FR-001) : « Documents » (icône dossier) au menu des deux rôles, après « Chantiers »
    au terrain ; la rubrique est marquée ouverte sur sa liste."""
    page = login_client(request.getfixturevalue(role)).get(reverse("documents:list"))
    nav = _nav(page.content.decode())
    link = re.search(r'<a class="nav-link i-folder"[^>]*>Documents</a>', nav)
    assert link and 'aria-current="page"' in link.group(0)
    if role == "technicien":
        assert nav.index(">Chantiers<") < nav.index(">Documents<") < nav.index("Groupes de")


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("role", "name"), [("technicien", "stock:take"), ("bureau", "stock:index")]
)
def test_the_depot_section_is_in_the_menu_and_marked_open(role, name, request, login_client):
    """Lot F9 (spec 017) : « Dépôt » (icône boîte) après « Documents » ; la liste du bureau ou
    « J'ai pris au dépôt » au terrain ; la rubrique est marquée ouverte sur sa page."""
    page = login_client(request.getfixturevalue(role)).get(reverse(name))
    nav = _nav(page.content.decode())
    link = re.search(r'<a class="nav-link i-box"[^>]*>Dépôt</a>', nav)
    assert link and f'href="{reverse(name)}"' in link.group(0)
    assert 'aria-current="page"' in link.group(0)
    assert nav.index(">Documents<") < nav.index(">Dépôt<")


@pytest.mark.django_db
def test_the_technicians_depot_lights_the_home_tab(login_client, technicien, bureau):
    """T-A21 : la barre d'onglets du terrain n'a pas de « Dépôt » ; « Accueil » s'allume sur
    « J'ai pris au dépôt », le menu garde « Dépôt » ouvert. Rien ne change pour le bureau."""
    home = f'<a class="tab i-home" href="{reverse("home")}" aria-current="page">Accueil</a>'
    page = login_client(technicien).get(reverse("stock:take")).content.decode()
    tabbar = re.search(r'<nav class="tabbar".*?</nav>', page, re.S).group(0)
    assert home in tabbar
    assert re.search(r'<a class="nav-link i-box"[^>]*aria-current="page"[^>]*>Dépôt</a>', page)
    page = login_client(bureau).get(reverse("stock:index")).content.decode()
    tabbar = re.search(r'<nav class="tabbar".*?</nav>', page, re.S).group(0)
    assert 'aria-current="page"' not in tabbar


def test_day_and_time_is_written_like_the_dashboard():
    """Heure d'une notification comme au tableau de bord (N-F6) : aujourd'hui, hier, la date."""
    now = timezone.localtime()
    noon = now.replace(hour=12, minute=5, second=0, microsecond=0)
    assert day_and_time(noon) == "aujourd'hui – 12:05"
    assert day_and_time(noon - timedelta(days=1)) == "hier – 12:05"
    old = timezone.make_aware(datetime(2026, 3, 9, 7, 30))
    assert day_and_time(old) == "09.03.2026 – 07:30"
    assert day_and_time(None) == ""
