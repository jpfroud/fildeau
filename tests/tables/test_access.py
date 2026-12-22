"""Droits de la rubrique « Tableaux » (lot F15, contracts/routes.md, FR-002, FR-013, TM-085).

Chaque adresse du lot est ouverte avec chaque rôle : un technicien reçoit 403 sans aucune donnée,
le Bureau 403 sur les statistiques et l'import ; une personne non connectée part vers la
connexion (inventaire des routes, tests/test_access_inventory.py). Les tableaux se lisent
seulement : aucune de leurs adresses n'accepte un envoi (FR-013). Chaque histoire ajoute ses
adresses aux listes ci-dessous.
"""

from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils.html import escape

from apps.worksites import finance
from apps.worksites.models import Worksite
from tests import pages
from tests.tables import make
from tests.test_access_inventory import ROUTES

pytestmark = pytest.mark.django_db

# Adresses des tableaux (GET, politique « office »), avec les valeurs d'exemple de leur adresse.
OFFICE_PAGES = [
    ("tables:index", {}),
    ("tables:worksites", {}),
    ("tables:export", {"table": "chantiers", "extension": "xlsx"}),
    ("tables:export", {"table": "chantiers", "extension": "csv"}),
    ("tables:no_order", {}),
    ("tables:export", {"table": "sans-bon", "extension": "xlsx"}),
    ("tables:hours", {}),
    ("tables:export", {"table": "heures", "extension": "csv"}),
    ("tables:to_invoice", {}),
    ("tables:export", {"table": "a-facturer", "extension": "xlsx"}),
    ("tables:maintenance", {}),
    ("tables:export", {"table": "entretiens", "extension": "csv"}),
]
# Adresses réservées à la Direction (statistiques et import), avec leur méthode.
DIRECTION_PAGES: list[tuple[str, dict, str]] = [
    ("tables:stats", {}, "get"),
    ("tables:import_template", {"kind": "articles", "fmt": "xlsx"}, "get"),
    ("tables:import_template", {"kind": "interventions", "fmt": "csv"}, "get"),
    ("tables:import", {}, "get"),
    ("tables:import_check", {}, "post"),
    ("tables:import_run", {}, "post"),
]
# Politique déclarée de chaque adresse du lot (D-345).
POLICIES = {name: "office" for name, _ in OFFICE_PAGES} | {
    name: "direction" for name, _, _ in DIRECTION_PAGES
}
# Onglets de la rubrique selon le rôle (research.md R3) : la Direction a aussi « Statistiques »
# et « Import ».
OFFICE_TABS = [
    ("tables:worksites", "Chantiers"),
    ("tables:no_order", "Sans bon reçu"),
    ("tables:hours", "Heures par mois"),
    ("tables:to_invoice", "À facturer"),
    ("tables:maintenance", "Entretiens à venir"),
]
DIRECTION_TABS = [*OFFICE_TABS, ("tables:stats", "Statistiques"), ("tables:import", "Import")]


def _url(name, kwargs):
    return reverse(name, kwargs=kwargs)


def _tabs(page: str) -> list[tuple[str, str]]:
    start = page.index('<nav class="tabs section-tabs"')
    nav = page[start : page.index("</nav>", start)]
    found = []
    for name, label in DIRECTION_TABS:
        if f'href="{reverse(name)}"' in nav:
            found.append((name, label))
    return found


def test_each_route_of_the_lot_declares_the_policy_of_its_role():
    declared = {
        name: pattern.callback.access_policy
        for name, pattern in ROUTES
        if name.startswith("tables:")
    }
    assert declared == POLICIES


def test_technician_is_refused_every_address_of_the_lot(field):
    for name, kwargs in OFFICE_PAGES:
        response = field.get(_url(name, kwargs))
        assert response.status_code == 403, name
        assert "tbl-" not in response.content.decode(), name
    for name, kwargs, method in DIRECTION_PAGES:
        response = getattr(field, method)(_url(name, kwargs))
        assert response.status_code == 403, name
        assert "tbl-" not in response.content.decode(), name


def test_office_is_refused_the_statistics_and_the_import(office):
    for name, kwargs, method in DIRECTION_PAGES:
        response = getattr(office, method)(_url(name, kwargs))
        assert response.status_code == 403, name


@pytest.mark.parametrize("role", ["office", "boss"])
def test_office_and_direction_open_each_table(request, role):
    client = request.getfixturevalue(role)
    for name, kwargs in OFFICE_PAGES:
        response = client.get(_url(name, kwargs), follow=True)
        assert response.status_code == 200, name


def test_the_section_opens_its_first_table(office):
    response = office.get(reverse("tables:index"))
    assert response.status_code == 302
    assert response.url == reverse("tables:worksites")


def test_tables_accept_no_submission(office):
    """FR-013 : aucune modification depuis un tableau ; un envoi reçoit 405."""
    for name, kwargs in OFFICE_PAGES:
        assert office.post(_url(name, kwargs)).status_code == 405, name


def test_office_sees_the_tabs_of_the_tables_only(office):
    page = office.get(reverse("tables:worksites")).content.decode()
    assert _tabs(page) == OFFICE_TABS
    assert f'href="{reverse("tables:worksites")}" aria-current="page">Chantiers</a>' in page


def test_direction_also_sees_the_statistics_and_import_tabs(boss):
    page = boss.get(reverse("tables:worksites")).content.decode()
    assert _tabs(page) == DIRECTION_TABS


# Rentabilité et coût horaire (US1, FR-004, SC-005, TM-085) -------------------------------------

WORKSITES = "/tableaux/chantiers/"
LEAKS = (make.RUNNING_PROFIT, make.FINISHED_PROFIT, make.PROFIT_RATE)


def _files(client, **params):
    for extension in ("xlsx", "csv"):
        data = client.get(reverse("tables:export", args=["chantiers", extension]), params).content
        rows = make.sheet_rows(data) if extension == "xlsx" else make.csv_rows(data)
        yield extension, make.file_text(rows)


@pytest.mark.parametrize(
    "params", [{}, {"tri": "profit", "ordre": "desc"}, {"profit": "1", "etat": "tous"}]
)
def test_office_never_reads_the_profitability(office, bureau, sites, params):
    make.hourly_rate(bureau)
    page = office.get(WORKSITES, params).content.decode()
    make.assert_no_office_leak(page, LEAKS, "page")
    for extension, text in _files(office, **params):
        make.assert_no_office_leak(text, LEAKS, extension)


def test_direction_reads_the_profitability_on_screen_and_in_both_files(boss, bureau, sites):
    """Décision 20 (lot L5, D-411) : le chiffre des chantiers terminés ou facturés, « — » pour
    les autres, la réserve sous le tableau ; le fichier garde les nombres."""
    make.hourly_rate(bureau)
    # Recette R55-4 (D-658) : les chantiers terminés et facturés sont hors de la vue par défaut.
    page = boss.get(WORKSITES, {"etat": "tous"}).content.decode()
    assert ">Rentabilité</a></th>" in page
    # Montants écrits « CHF 16'504.00 » (lot L1, D-391), l'apostrophe échappée dans la page.
    assert "CHF 16&#x27;504.00" in page and "CHF 48&#x27;064.00" in page
    assert "46&#x27;534" not in page  # le chantier en cours : « — »
    assert f'<p class="hint tbl-note">{escape(finance.PROFIT_RESERVE)}</p>' in page
    for extension, text in _files(boss, etat="tous"):
        assert "Rentabilité" in text, extension
        assert "16504" in text and "48064" in text, extension
        assert "46534.5" not in text, extension


def test_a_loss_is_written_in_words_on_screen_and_as_a_number_in_the_file(boss, bureau, sites):
    Worksite.objects.filter(pk=sites.finished.pk).update(quote_amount=Decimal("1000.00"))
    make.hourly_rate(bureau)  # 2 400 min × 87,40 ÷ 60 = 3 496,00 : perte de 2 496,00
    page = boss.get(WORKSITES, {"etat": "tous"}).content.decode()
    assert '<td class="tbl-profit" data-label="Rentabilité">Perte de CHF 2&#x27;496.00</td>' in page
    for extension, text in _files(boss, etat="tous"):
        assert "-2496" in text, extension


def test_office_reads_no_profitability_reserve(office, bureau, sites):
    make.hourly_rate(bureau)
    page = office.get(WORKSITES).content.decode()
    pages.assert_absent(page, ("tbl-note", "Rentabilité", "Sans le matériel", "sans le matériel"))
