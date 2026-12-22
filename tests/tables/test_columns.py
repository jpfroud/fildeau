"""Colonnes et tableaux du bureau (lot F15, data-model.md « Colonnes d'un tableau », FR-009,
FR-010, D-345).

Colonnes déclarées une fois, servies à l'écran, au tri et à l'export ; une colonne de la
Direction n'existe pas pour le Bureau, ni comme clé de tri ; tri stable, valeurs vides en
dernier ; pages de 50 lignes ; une valeur absente s'écrit « — » et laisse la cellule vide.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.http import QueryDict

from apps.tables import columns
from apps.tables.columns import Column, Link, Ordering, Table
from tests import pages

NUMBER = Column("number", "Numéro", "link")
CLIENT = Column("client", "Client")
QUOTE = Column("quote", "Devis", "money")
HOURS = Column("hours", "Heures du chantier", "minutes")
DUE = Column("due", "Échéance", "date")
LATE = Column("late", "Retard", "days")
WORKS = Column("works", "Travaux à facturer", "int")
PROFIT = Column("profit", "Rentabilité", "money", roles="direction")
NOTE = Column("note", "Note", sortable=False)
TABLE = Table(
    slug="essai",
    title="Essai",
    columns=(NUMBER, CLIENT, QUOTE, HOURS, DUE, LATE, WORKS, PROFIT, NOTE),
    sort="number",
    empty="Aucune ligne d'essai.",
)


class _User:
    def __init__(self, role):
        self.role = role

    def allows(self, policy):
        return {"office": True, "direction": self.role == "direction"}[policy]


BUREAU = _User("bureau")
DIRECTION = _User("direction")


def _row(number, client="", **values):
    return {"number": Link(number, f"/fiche/{number}/"), "client": client, **values}


def _numbers(rows):
    return [row["number"].text for row in rows]


def _params(text=""):
    return QueryDict(text)


def test_a_column_refuses_an_unknown_kind_or_role():
    with pytest.raises(ValueError, match="Sorte"):
        Column("x", "X", "euros")
    with pytest.raises(ValueError, match="rôle"):
        Column("x", "X", roles="field")


def test_a_table_sorts_by_default_on_a_sortable_office_column():
    with pytest.raises(ValueError, match="tri"):
        Table(slug="t", title="T", columns=(NUMBER, PROFIT), sort="profit")
    with pytest.raises(ValueError, match="tri"):
        Table(slug="t", title="T", columns=(NUMBER, NOTE), sort="note")


def test_office_loses_the_direction_columns_before_anything_else():
    assert PROFIT not in TABLE.columns_for(BUREAU)
    assert TABLE.columns_for(DIRECTION) == TABLE.columns


def test_default_ordering_is_the_table_one():
    assert columns.ordering(TABLE, TABLE.columns_for(BUREAU), _params()) == Ordering(
        "number", "asc"
    )


def test_unknown_forbidden_or_unsortable_keys_are_ignored():
    office = TABLE.columns_for(BUREAU)
    for text in ("tri=inconnue", "tri=profit&ordre=desc", "tri=note", "tri="):
        assert columns.ordering(TABLE, office, _params(text)) == Ordering("number", "asc"), text
    boss = TABLE.columns_for(DIRECTION)
    assert columns.ordering(TABLE, boss, _params("tri=profit&ordre=desc")) == Ordering(
        "profit", "desc"
    )
    assert columns.ordering(TABLE, boss, _params("tri=quote&ordre=n'importe")) == Ordering(
        "quote", "asc"
    )


def test_sort_is_stable_with_empty_values_last_in_both_orders():
    rows = [
        _row("CH-1", quote=Decimal("100")),
        _row("CH-2", quote=None),
        _row("CH-3", quote=Decimal("50")),
        _row("CH-4", quote=Decimal("100")),
        _row("CH-5", quote=None),
    ]
    office = TABLE.columns_for(BUREAU)
    up = columns.sort_rows(rows, office, Ordering("quote", "asc"))
    assert _numbers(up) == ["CH-3", "CH-1", "CH-4", "CH-2", "CH-5"]
    down = columns.sort_rows(rows, office, Ordering("quote", "desc"))
    assert _numbers(down) == ["CH-1", "CH-4", "CH-3", "CH-2", "CH-5"]


def test_text_sorts_without_case_or_accents_and_links_by_their_text():
    rows = [
        _row("CH-3", client="Zèbre Exemple"),
        _row("CH-1", client="élise Rivière"),
        _row("CH-2", client="Denis Exemple"),
        _row("CH-4", client=""),
    ]
    office = TABLE.columns_for(BUREAU)
    assert _numbers(columns.sort_rows(rows, office, Ordering("client", "asc"))) == [
        "CH-2",
        "CH-1",
        "CH-3",
        "CH-4",
    ]
    assert _numbers(columns.sort_rows(rows, office, Ordering("number", "desc"))) == [
        "CH-4",
        "CH-3",
        "CH-2",
        "CH-1",
    ]


def test_pages_hold_fifty_rows_and_count_every_filtered_row():
    rows = [_row(f"CH-{index:03d}") for index in range(1, 121)]
    page = columns.paginate(rows, "2")
    assert len(page.object_list) == 50
    assert _numbers(page.object_list)[0] == "CH-051"
    assert page.paginator.count == 120
    assert page.paginator.num_pages == 3
    assert columns.paginate(rows, "99").number == 3
    assert columns.paginate(rows, "deux").number == 1
    assert columns.paginate([], "1").paginator.count == 0


def test_cells_write_each_kind_and_an_absent_value_as_a_dash():
    def text(column, value):
        return columns.cell(column, value).text

    assert text(QUOTE, Decimal("48763.20")) == "CHF 48'763.20"  # D-391
    assert text(QUOTE, Decimal("-120.50")) == "CHF -120.50"
    assert text(HOURS, 5790) == "96 h 30"
    assert text(HOURS, 0) == "0 h"
    assert text(DUE, date(2026, 12, 5)) == "05.12.2026"
    assert text(LATE, 12) == "12 jours"
    assert text(LATE, 1) == "1 jour"
    assert text(WORKS, 3) == "3"
    for column in (QUOTE, HOURS, DUE, LATE, WORKS, CLIENT, NUMBER):
        assert text(column, None) == "—", column.key
    link = columns.cell(NUMBER, Link("CH-2026-001", "/chantiers/CH-2026-001/"))
    assert (link.text, link.url) == ("CH-2026-001", "/chantiers/CH-2026-001/")
    assert columns.cell(CLIENT, "").text == "—"


def test_file_values_are_real_spreadsheet_values_and_empty_when_absent():
    def value(column, raw):
        return columns.file_value(column, raw)

    assert value(QUOTE, Decimal("48763.20")) == Decimal("48763.20")
    assert value(HOURS, 5790) == Decimal("96.50")
    # Recette R55-2 (D-659) : la valeur exacte, que le tableur montre à deux décimales.
    assert value(HOURS, 20) == Decimal(20) / Decimal(60)
    assert value(LATE, 12) == 12
    assert isinstance(value(LATE, 12), int)  # R55-3 : sans décimales
    assert value(WORKS, 3) == Decimal("3")
    assert value(DUE, date(2026, 12, 5)) == date(2026, 12, 5)
    assert value(NUMBER, Link("CH-2026-001", "/x/")) == "CH-2026-001"
    assert value(CLIENT, "=1+1") == "=1+1"  # neutralisé par le tableur partagé (exports)
    for column in (QUOTE, HOURS, DUE, LATE, WORKS, CLIENT, NUMBER):
        assert value(column, None) == "", column.key


def test_heads_link_to_the_sort_and_keep_the_filters_without_the_page():
    office = TABLE.columns_for(BUREAU)
    params = _params("etat=en_cours&q=villa&page=3&tri=quote&ordre=asc")
    heads = {
        head.column.key: head for head in columns.heads(office, Ordering("quote", "asc"), params)
    }
    assert heads["quote"].sort == "ascending"
    assert heads["quote"].url == "?etat=en_cours&q=villa&tri=quote&ordre=desc#col-quote"
    assert heads["client"].sort == ""
    assert heads["client"].url == "?etat=en_cours&q=villa&tri=client&ordre=asc#col-client"
    assert heads["note"].url == ""
    down = columns.heads(office, Ordering("quote", "desc"), params)
    assert next(head for head in down if head.column.key == "quote").sort == "descending"


def test_text_columns_are_wide_enough_for_two_lines_of_their_longest_text():
    """Recette R55-9 (D-786) : à l'ordinateur, une colonne de texte prend la largeur qui fait
    tenir son plus long texte de la page en deux lignes (par paliers de 2 rem) ; un numéro
    (jamais coupé) et un texte court n'en ont pas ; la première de deux colonnes gardées en vue
    garde sa largeur fixe."""
    shown = (
        Column("number", "Numéro", "link", nowrap=True),
        Column("client", "Client"),
        Column("note", "Note"),
    )
    long = "Gérance immobilière du Grand-Pré et associés"
    rows = columns.display_rows(
        [{"number": Link("CH-2026-001", "/x"), "client": long, "note": "Fuite"}], shown
    )
    heads = columns.heads(shown, Ordering("number", "asc"), QueryDict(""))
    assert [head.width for head in columns.with_widths(heads, rows, 1)] == [0, 14, 0]
    rows = columns.display_rows([{"client": "Régie Exemple Fictive", "note": "Fuite"}], shown)
    assert [head.width for head in columns.with_widths(heads, rows, 1)] == [0, 8, 0]
    shown = (Column("client", "Client"), shown[0])
    rows = columns.display_rows([{"client": long, "number": Link("CH-2026-001", "/x")}], shown)
    heads = columns.heads(shown, Ordering("number", "asc"), QueryDict(""))
    assert [head.width for head in columns.with_widths(heads, rows, 2)] == [0, 0]


def test_the_query_of_the_page_keeps_the_filters_and_the_sort():
    params = _params("etat=annule&q=villa&page=3&tri=quote&ordre=desc")
    assert columns.query_without_page(params) == "etat=annule&q=villa&tri=quote&ordre=desc"
    assert columns.query_without_page(_params("page=2")) == ""


def test_a_note_shows_its_reason_sorts_last_and_leaves_the_file_empty():
    hours = columns.Column("hours", "Heures", "minutes")
    missing = columns.Note("Heures pas disponibles")
    assert columns.cell(hours, missing) == columns.Cell("minutes", "Heures pas disponibles")
    assert columns.file_value(hours, missing) == ""
    rows = [{"hours": missing}, {"hours": 90}, {"hours": 30}]
    for order in columns.ORDERS:
        found = columns.sort_rows(rows, [hours], columns.Ordering("hours", order))
        assert found[-1]["hours"] is missing


def test_texts_with_numbers_sort_as_read():
    number = columns.Column("number", "Numéro", "link")
    rows = [
        {"number": columns.Link("CH-2026-10", "/10/")},
        {"number": columns.Link("CH-2026-9", "/9/")},
        {"number": columns.Link("ch-2026-11", "/11/")},
    ]
    found = columns.sort_rows(rows, [number], columns.Ordering("number", "asc"))
    assert [row["number"].text for row in found] == ["CH-2026-9", "CH-2026-10", "ch-2026-11"]
    progress = columns.Column("progress", "Avancement")
    rows = [{"progress": "10 / 12"}, {"progress": "3 / 5"}]
    found = columns.sort_rows(rows, [progress], columns.Ordering("progress", "asc"))
    assert [row["progress"] for row in found] == ["3 / 5", "10 / 12"]


def test_a_loss_is_written_as_a_loss_and_stays_a_number_in_the_file():
    """Décision 20 du plan bureau (D-430) : « Perte de CHF … » à l'écran, nombre négatif dans le
    fichier ; colonne alignée à droite comme un montant."""
    profit = Column("profit", "Rentabilité", "profit", roles="direction")
    assert columns.cell(profit, Decimal("-1200.50")).text == "Perte de CHF 1'200.50"
    assert columns.cell(profit, Decimal("16504")).text == "CHF 16'504.00"
    assert columns.cell(profit, None).text == columns.ABSENT
    assert columns.file_value(profit, Decimal("-1200.50")) == Decimal("-1200.50")


def test_a_state_shows_in_its_pill_and_stays_a_word_in_the_file():
    """G10 et G13 : l'état dans la pastille de sa couleur, comme ailleurs ; un retard en rouge ;
    le mot seul dans le fichier, trié comme un mot ; l'avancement en mots."""
    state = Column("state", "État")
    shown = columns.cell(state, columns.Pill("En cours", "late"))
    assert (shown.text, shown.pill, shown.tone) == ("En cours", True, "late")
    assert columns.file_value(state, columns.Pill("Terminé", "live")) == "Terminé"
    late = Column("late", "Retard", "days", tone="late")
    assert columns.cell(late, 4) == columns.Cell("days", "4 jours", pill=True, tone="late")
    assert columns.cell(late, None).pill is False
    assert columns.file_value(late, 4) == Decimal(4)
    rows = [{"state": columns.Pill("Terminé", "live")}, {"state": columns.Pill("En cours", "ok")}]
    found = columns.sort_rows(rows, [state], columns.Ordering("state", "asc"))
    assert [row["state"].text for row in found] == ["En cours", "Terminé"]
    assert columns.steps_text(1, 3) == "1 étape sur 3"
    assert columns.steps_text(2, 3) == "2 étapes sur 3"
    assert columns.steps_text(0, 0) == "Aucune étape"


def test_clear_the_filters_shows_only_with_a_filter(boss):
    """G7 : « Effacer les filtres » seulement quand un filtre ou une recherche est choisi."""
    page = boss.get("/tableaux/chantiers/").content.decode()
    assert "Effacer les filtres" not in page and 'class="filter-submit">Filtrer<' in page
    page = pages.as_read(boss.get("/tableaux/chantiers/", {"q": "essai"}).content.decode())
    # Aucune ligne : le lien est un bouton de la carte de la liste vide (D-606).
    assert '<a class="button secondary" href="/tableaux/chantiers/">Effacer les filtres</a>' in page


def test_zero_days_reads_today():
    """F12 : « Aujourd'hui » plutôt que « 0 jours »."""
    from apps.tables.columns import days_text

    assert [days_text(days) for days in (0, 1, 12)] == ["Aujourd'hui", "1 jour", "12 jours"]


def test_the_to_invoice_table_says_what_and_how_much():
    """G9 : objet ou nom du chantier, heures facturables, travaux supplémentaires, et le lien
    vers la page « À facturer »."""
    from apps.tables.sources.to_invoice import TABLE

    labels = [column.label for column in TABLE.columns]
    assert labels[2:4] == ["Objet ou nom du chantier", "Demandeur ou client"]
    assert {"Heures facturables", "Travaux supplémentaires"} <= set(labels)
    assert TABLE.related == ("billing:to_invoice", "Facturer depuis la page « À facturer »")
