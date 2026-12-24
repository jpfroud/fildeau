"""Export de la liste filtrée : exactement la liste de la vue de suivi (T159).

US6-1, US6-4, FR-048, CA-8, SC-009, D-053, D-054, D-056. Le fichier reprend toutes les pages,
dans l'ordre de l'écran, avec ses colonnes ; seule différence permise : l'apostrophe devant une
valeur qui commencerait une formule.
"""

import csv
import io
import math
import re
from datetime import UTC, date, datetime
from html.parser import HTMLParser

import pytest
from django.utils import timezone
from openpyxl import load_workbook

from apps.core.models import AuditEntry
from apps.exports import spreadsheet
from apps.interventions import tracking
from apps.interventions.models import Intervention
from tests import factories

pytestmark = pytest.mark.django_db

TRACKING = "/suivi/"
XLSX = "/exports/liste.xlsx"
CSV = "/exports/liste.csv"
COUNT = re.compile(r'role="status"><strong>(\d+) intervention')


def _card_cell(attrs) -> bool:
    return "iv-cell" in (dict(attrs).get("class") or "")


# Hors des valeurs : le badge « Urgent », l'état d'une urgence ouverte et les mentions grises
# (« Rendez-vous » ou « Réception » sous la date, « Aucun » intervenant, N-G11).
SKIPPED = {"badge", "urg-state", "hint"}


def _skipped(attrs) -> bool:
    return bool(SKIPPED & set((dict(attrs).get("class") or "").split()))


class _Table(HTMLParser):
    """Cellules du tableau de la vue de suivi, telles qu'affichées (sans ``SKIPPED`` ni la carte
    des petits écrans, décision 13)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._body = False
        self._row = self._cell = None
        self._skip = 0  # profondeur dans un élément sauté

    def handle_starttag(self, tag, attrs):
        if tag == "tbody":
            self._body = True
        elif self._body and tag == "tr":
            self._row = []
        elif self._row is not None and tag == "td" and not _card_cell(attrs):
            self._cell = []
        elif self._cell is not None and tag == "br":
            self._cell.append("\n")
        elif self._cell is not None and tag == "span" and (self._skip or _skipped(attrs)):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag == "span" and self._skip:
            self._skip -= 1
        elif tag == "td" and self._cell is not None:
            self._row.append("".join(self._cell).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None
        elif tag == "tbody":
            self._body = False

    def handle_data(self, data):
        if self._cell is not None and not self._skip:
            self._cell.append(data)


def _screen(client, params=None) -> list[list[str]]:
    """Toutes les lignes affichées par la vue de suivi, page après page."""
    params = dict(params or {})
    first = client.get(TRACKING, params).content.decode()
    count = int(COUNT.search(first).group(1))
    rows = []
    for number in range(1, max(1, math.ceil(count / 50)) + 1):
        table = _Table()
        table.feed(client.get(TRACKING, {**params, "page": number}).content.decode())
        rows.extend(table.rows)
    assert len(rows) == count
    return rows


def _same_list(rows, screen) -> None:
    """Le fichier a la liste de l'écran (CA-8) : mêmes lignes, même ordre, mêmes valeurs. La
    dernière colonne de l'écran dit l'intervenant ; celle du fichier garde la référence de
    facture de chaque intervention (N-G11, D-593)."""
    assert rows[0] == list(tracking.COLUMNS)
    assert [row[:-1] for row in rows[1:]] == [
        [spreadsheet.neutralize(value) for value in row[:-1]] for row in screen
    ]
    refs = dict(Intervention.objects.values_list("number", "invoice_ref"))
    assert [row[-1] for row in rows[1:]] == [refs[row[0]] for row in rows[1:]]


def _xlsx(response) -> list[list[str]]:
    sheet = load_workbook(io.BytesIO(response.content)).active

    def shown(cell):
        if isinstance(cell.value, datetime):
            return f"{cell.value:%d.%m.%Y}"
        return "" if cell.value is None else cell.value

    return [[shown(cell) for cell in row] for row in sheet.iter_rows()]


def _csv(response) -> list[list[str]]:
    text = response.content.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text, newline=""), delimiter=";"))


@pytest.fixture
def many(bureau):
    """55 demandes fictives, plus d'une page ; des jours communs pour vérifier l'ordre."""
    for n in range(55):
        intervention = factories.intervention(
            bureau, requester_=factories.requester(f"Régie Fictive {n:02d}")
        )
        Intervention.objects.filter(pk=intervention.pk).update(
            created_at=datetime(2026, 11, 1 + n % 20, 9, 0, tzinfo=UTC)
        )


def _planned(bureau, worker, day, status, *, requester, street, **extra):
    location = factories.location(factories.building(street=street))
    intervention = factories.planned(
        bureau, [worker], day, requester_=requester, location_=location, **extra
    )
    factories.force_status(intervention, status)
    return intervention


@pytest.fixture
def world(bureau, technicien):
    """Interventions fictives de décembre et de novembre, et des valeurs piégées."""
    alpha = factories.requester("Régie Alpha")
    tricky = factories.requester('=HYPERLINK("https://exemple.invalid";"clic")')
    done = _planned(
        bureau, technicien, date(2026, 12, 7), "terminee", requester=alpha, street="Rue du Lac"
    )
    urgent = _planned(
        bureau,
        technicien,
        date(2026, 12, 9),
        "terminee",
        requester=tricky,
        street="@SUM(A1)",
        priority="urgent",
    )
    _planned(
        bureau, technicien, date(2026, 11, 30), "terminee", requester=alpha, street="Rue Haute"
    )
    billed = _planned(
        bureau, technicien, date(2026, 12, 2), "facturee", requester=alpha, street="Chemin Vert"
    )
    factories.intervention(
        bureau, requester_=factories.requester("+41 Gérance"), description="Pas encore planifiée."
    )
    return {"done": done.number, "urgent": urgent.number, "billed": billed.number}


@pytest.mark.parametrize(("url", "read"), [(XLSX, _xlsx), (CSV, _csv)], ids=["xlsx", "csv"])
def test_every_page_of_the_screen_list_is_in_the_file(office, many, url, read):
    screen = _screen(office, {"etat": "toutes"})
    assert len(screen) == 55
    # La page affichée ne compte pas : le fichier a toute la liste.
    response = office.get(url, {"etat": "toutes", "page": "2"})
    assert response.status_code == 200
    _same_list(read(response), screen)


@pytest.mark.parametrize(("url", "read"), [(XLSX, _xlsx), (CSV, _csv)], ids=["xlsx", "csv"])
def test_the_month_to_invoice_is_the_screen_list(office, world, url, read):
    filters = {"etat": "terminee", "du": "01.12.2026", "au": "31.12.2026"}
    screen = _screen(office, filters)
    assert [row[0] for row in screen] == [world["urgent"], world["done"]]
    _same_list(read(office.get(url, filters)), screen)


@pytest.mark.parametrize(("url", "read"), [(XLSX, _xlsx), (CSV, _csv)], ids=["xlsx", "csv"])
def test_without_filters_the_file_follows_the_default_state(office, world, url, read):
    screen = _screen(office)
    assert world["billed"] not in [row[0] for row in screen]
    _same_list(read(office.get(url)), screen)


def test_the_pages_are_also_above_a_long_list(office, many):
    """Liste t1 n° 12, D-606 : plus d'une page, les pages aussi au-dessus de la liste, marquées
    « première page » sur la page 1 (le téléphone et la tablette ne les montrent qu'à partir de la
    page 2) ; une seule page, aucune."""
    for number, top in (
        (1, '<nav class="pagination pagination--top pagination--first" aria-label="Pages, en haut'),
        (2, '<nav class="pagination pagination--top" aria-label="Pages, en haut de la liste">'),
    ):
        page = office.get(TRACKING, {"etat": "toutes", "page": number}).content.decode()
        assert page.count('<nav class="pagination') == 2
        assert page.index(top) < page.index("<table")
        assert page.index("<table") < page.index('<nav class="pagination" aria-label="Pages">')
    single = office.get(TRACKING, {"etat": "toutes", "q": "Fictive 07"}).content.decode()
    assert "<table" in single and '<nav class="pagination' not in single


def test_a_formula_typed_in_a_name_or_an_address_stays_text(office, world):
    filters = {"etat": "terminee", "q": world["urgent"]}
    screen = _screen(office, filters)
    assert screen[0][3] == '=HYPERLINK("https://exemple.invalid";"clic")'
    assert screen[0][4].startswith("@SUM(A1) ")
    for row in (_xlsx(office.get(XLSX, filters))[1], _csv(office.get(CSV, filters))[1]):
        assert row[3] == "'" + screen[0][3]
        assert row[4] == "'" + screen[0][4]
    sheet = load_workbook(io.BytesIO(office.get(XLSX, filters).content)).active
    assert all(cell.data_type != "f" for row in sheet.iter_rows() for cell in row)


@pytest.mark.parametrize(
    ("url", "kind", "extension"),
    [
        (XLSX, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
        (CSV, "text/csv; charset=utf-8", "csv"),
    ],
)
def test_the_file_is_downloaded_never_kept_and_named_by_day(office, world, url, kind, extension):
    response = office.get(url, {"demandeur": "Alpha", "q": "Lac"})
    assert response.status_code == 200
    assert response["Content-Type"] == kind
    name = f"suivi-{timezone.localdate():%Y-%m-%d}.{extension}"
    assert response["Content-Disposition"] == f'attachment; filename="{name}"'
    assert response["Cache-Control"] == "no-store"
    assert response["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("url", [XLSX, CSV])
@pytest.mark.parametrize(
    "params",
    [
        {"du": "31.02.2026", "demandeur": "Alpha", "page": "3"},
        {"etat": "inconnu"},
        {"du": "14.12.2026", "au": "01.12.2026"},
    ],
)
def test_an_invalid_filter_gives_back_the_screen_and_no_file(office, world, url, params):
    response = office.get(url, params)
    assert response.status_code == 302
    expected = {key: value for key, value in params.items() if key != "page"}
    assert response.url.startswith(f"{TRACKING}?")
    assert dict(re.findall(r"([^?&=]+)=([^&]*)", response.url)) == expected
    assert "Content-Disposition" not in response
    assert not AuditEntry.objects.filter(action="export.list").exists()
    page = office.get(response.url).content.decode()
    assert "Aucune liste n'est affichée" in page


@pytest.mark.parametrize(("url", "read"), [(XLSX, _xlsx), (CSV, _csv)], ids=["xlsx", "csv"])
def test_an_empty_list_gives_the_headers_only(office, world, url, read):
    response = office.get(url, {"demandeur": "Inconnue"})
    assert response.status_code == 200
    assert read(response) == [list(tracking.COLUMNS)]


@pytest.mark.parametrize("extension", ["xlsx", "csv"])
def test_each_export_is_journalised_without_its_filters(office, bureau, world, extension):
    office.get(f"/exports/liste.{extension}", {"etat": "terminee", "demandeur": "Alpha"})
    entry = AuditEntry.objects.get(action="export.list")
    assert entry.actor == bureau
    assert (entry.object_type, entry.field, entry.new_value) == (
        "export",
        extension,
        "2 interventions",
    )
    assert "Alpha" not in f"{entry.object_id}{entry.old_value}{entry.new_value}"


def test_a_list_of_one_is_journalised_in_the_singular(office, world):
    office.get(CSV, {"q": world["billed"], "etat": "toutes"})
    assert AuditEntry.objects.get(action="export.list").new_value == "1 intervention"


def test_the_export_does_not_query_row_by_row(office, many, django_assert_max_num_queries):
    with django_assert_max_num_queries(10):
        response = office.get(XLSX, {"etat": "toutes"})
    assert len(_xlsx(response)) == 56


def test_the_screen_offers_both_exports_with_its_filters(office, world):
    page = office.get(TRACKING, {"demandeur": "Alpha", "page": "1"}).content.decode()
    # Liens ordinaires (sans attribut download) : si la session a pris fin, la connexion
    # s'affiche au lieu d'être enregistrée comme un fichier.
    assert (
        '<a class="button secondary" href="/exports/liste.xlsx?demandeur=Alpha" data-export>'
        in page
    )
    assert (
        '<a class="button secondary" href="/exports/liste.csv?demandeur=Alpha" data-export>' in page
    )
    assert ">Exporter vers Excel</a>" in page
    assert ">Exporter en CSV</a>" in page
    # Un seul « Exporter », replié, sous la liste (N-G11, décision 23).
    assert '<details class="list-exports">' in page
    assert '<summary class="button secondary">Exporter</summary>' in page
    # Le CSV est un format brut : Excel peut y lire un numéro comme une date (D-054).
    assert "le CSV est un format brut" in page
    unfiltered = office.get(TRACKING).content.decode()
    assert 'href="/exports/liste.xlsx"' in unfiltered


@pytest.mark.parametrize("params", [{"demandeur": "Inconnue"}, {"du": "31.02.2026"}])
def test_no_export_is_offered_without_a_list(office, world, params):
    page = office.get(TRACKING, params).content.decode()
    assert "/exports/liste" not in page
