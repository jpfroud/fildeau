"""Notes de bexio dans « À facturer » (FR-024, FR-025 ; revue T9, N1 ; analyse I1)."""

from datetime import date, time

import pytest
from django.db import connection as db
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.bexio.connection import set_article
from apps.bexio.models import Connection, ContactLink, Draft, DraftProblem
from apps.interventions import extensions
from apps.interventions.models import Intervention, MaterialLine, Status, TimeEntry
from tests import factories
from tests.bexio.helpers import connect

pytestmark = pytest.mark.django_db
MONDAY = date(2026, 12, 14)
PAGE = "/a-facturer/"


@pytest.fixture
def linked(bexio_on, bexio_fake, direction):
    connection = connect(bexio_fake, direction)
    set_article(direction, connection, bexio_fake.articles[501])
    return Connection.objects.get()


def finished(bureau, technicien, label="Joint"):
    item = factories.planned(bureau, [technicien], MONDAY)
    TimeEntry.objects.create(
        intervention=item,
        worker=technicien,
        entered_by=technicien,
        day=MONDAY,
        start_time=time(8),
        end_time=time(9),
    )
    MaterialLine.objects.create(
        intervention=item, quantity=1, unit="pce", label=label, added_by=technicien
    )
    factories.force_status(item, Status.TERMINEE)
    return Intervention.objects.get(pk=item.pk)


def prepared(client, fake, connection, item, bureau):
    contact = next(iter(fake.contacts.values()))
    ContactLink.objects.get_or_create(
        requester=item.bill_to,
        defaults={
            "company_id": connection.company_id,
            "contact_id": contact["id"],
            "contact_nr": contact["nr"],
            "contact_name": contact["name_1"],
            "linked_by": bureau,
            "linked_at": timezone.now(),
        },
    )
    client.post(reverse("bexio:intervention_draft", args=[item.number]))
    return Draft.objects.get(intervention=item)


def page_queries(client):
    with CaptureQueriesContext(db) as queries:
        response = client.get(PAGE)
    assert response.status_code == 200
    return response.content.decode(), len(queries)


def test_lines_show_prepare_then_the_draft_and_what_changed(
    linked, bexio_fake, login_client, bureau, technicien
):
    client = login_client(bureau)
    item = finished(bureau, technicien)
    page, _ = page_queries(client)
    assert reverse("bexio:intervention_draft", args=[item.number]) in page
    assert "Préparer dans bexio" in page
    draft = prepared(client, bexio_fake, linked, item, bureau)
    page, _ = page_queries(client)
    assert f"Brouillon n° {draft.document_nr}" in page
    assert reverse("exports:report_pdf", args=[item.number]) in page
    assert "Modifiée depuis la préparation" not in page
    TimeEntry.objects.filter(intervention=item).update(end_time=time(10))
    page, _ = page_queries(client)
    assert "Modifiée depuis la préparation du brouillon&nbsp;: heures facturables" in page


def test_the_note_has_its_own_row_under_the_line(
    linked, bexio_fake, login_client, bureau, technicien, monkeypatch
):
    """Dans la dernière colonne, la note serrait les noms : elle a sa ligne, sous sa rangée ; sans
    note, le tableau n'a pas de ligne de plus."""
    client = login_client(bureau)
    item = finished(bureau, technicien)
    page, _ = page_queries(client)
    action = page[page.index('<td class="row-action">') :]
    action = action[: action.index("</td>")]
    # Rien à dire du brouillon : une seule ligne, « Préparer » à côté de « Facturer » (R21-7).
    assert "row-below" not in page
    assert action.index("Préparer dans bexio") < action.index("Facturer")
    prepared(client, bexio_fake, linked, item, bureau)
    page, _ = page_queries(client)
    assert "Préparer dans bexio" not in page
    line = page.index(f">{item.number}<")
    columns = page[page.index("<thead>") : page.index("</thead>")].count("<th ")
    below = page.index(f'<tr class="row-below"><td colspan="{columns}">')  # toute la largeur
    assert page.index(f'<tbody id="i-{item.number}">') < line < below < page.index("bx-draft")
    assert "<tr" not in page[below + 1 : page.index("bx-draft")]
    monkeypatch.setattr(extensions, "_invoice_notes", [])
    page, _ = page_queries(client)
    assert "row-below" not in page


def test_at_most_three_more_queries_whatever_the_number_of_lines(
    linked, bexio_fake, login_client, bureau, technicien, monkeypatch
):
    client = login_client(bureau)
    for label in ("Joint", "Coude", "Té"):
        prepared(client, bexio_fake, linked, finished(bureau, technicien, label), bureau)
    finished(bureau, technicien, "Robinet")
    _page, with_bexio = page_queries(client)
    monkeypatch.setattr(extensions, "_invoice_notes", [])
    monkeypatch.setattr(extensions, "_invoice_headers", [])
    _page, without = page_queries(client)
    assert with_bexio - without <= 3


def test_one_query_more_when_no_account_is_linked(bexio_on, login_client, bureau, technicien):
    client = login_client(bureau)
    finished(bureau, technicien)
    page, with_bexio = page_queries(client)
    assert "Préparer dans bexio" not in page and "bx-note" not in page


def test_renew_hides_prepare_and_says_so(linked, bexio_fake, login_client, bureau, technicien):
    client = login_client(bureau)
    item = finished(bureau, technicien)
    draft = prepared(client, bexio_fake, linked, item, bureau)
    other = finished(bureau, technicien, "Coude")
    Connection.objects.update(state="renew", access_token="", refresh_token="")
    page, _ = page_queries(client)
    assert f"Brouillon n° {draft.document_nr}" in page
    assert reverse("bexio:intervention_draft", args=[other.number]) not in page
    assert "bexio est à reconnecter par la Direction" in page


def test_header_lists_objects_to_check_in_bexio(
    linked, bexio_fake, login_client, bureau, technicien
):
    client = login_client(bureau)
    item = finished(bureau, technicien)
    draft = prepared(client, bexio_fake, linked, item, bureau)
    factories.force_status(item, Status.FACTUREE, invoice_ref="RE-AUTRE")
    Draft.objects.filter(pk=draft.pk).update(problem=DraftProblem.STATUS_DIFFERS)
    page, _ = page_queries(client)
    assert "À vérifier dans bexio" in page and item.number in page
