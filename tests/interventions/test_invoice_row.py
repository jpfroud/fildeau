"""« À facturer » (décision 27 du plan commun ; G9 et G17 de la relecture du bureau ; D-443) :
« Facturer » sur chaque ligne, qui ouvre bexio, et « Noter la facture », qui mène à sa référence
(D-865) ; colonnes « Numéro »,
« Date », « Travail et lieu », « Facturer à » (le demandeur dessous seulement s'il est
différent), « Durée à facturer » ; le nombre sur l'onglet. Données fictives.
"""

import re
from datetime import date

import pytest
from django.urls import reverse

from apps.core.bexio_page import NEW_INVOICE_URL
from apps.interventions.models import Status
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
URL = "/a-facturer/"
TO_BILL = ("Durée à facturer", "Action")


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _completed(bureau, worker, **extra):
    intervention = factories.planned(bureau, [worker], MONDAY, **extra)
    factories.force_status(intervention, Status.TERMINEE)
    intervention.refresh_from_db()
    return intervention


def _page(client) -> str:
    response = client.get(URL)
    assert response.status_code == 200
    return response.content.decode().replace("&#x27;", "'")


def _row(page: str, intervention) -> str:
    row = page[page.index(f">{intervention.number}</a>") :]
    return row[: row.index("</tr>")]


def _links(html: str) -> list[tuple[str, str]]:
    """Chaque lien : ses attributs et son texte lu."""
    found = re.findall(r"<a ([^>]*)>(.*?)</a>", html, re.S)
    return [(attributes, re.sub(r"<[^>]+>", "", text).strip()) for attributes, text in found]


def test_each_row_opens_bexio_and_keeps_the_way_to_the_reference(office, bureau, technicien):
    """D-865 : « Facturer » ouvre « Nouvelle facture » de bexio, dans un nouvel onglet et sans rien
    de l'intervention ; « Noter la facture » mène à la référence, qui la sort de la liste."""
    first = _completed(bureau, technicien)
    second = _completed(bureau, technicien)
    page = _page(office)
    for intervention in (first, second):
        links = _links(_row(page, intervention))
        [(invoice, said)] = [link for link in links if link[1].startswith("Facturer")]
        assert said == (f"Facturer l'intervention {intervention.number} dans bexio (nouvel onglet)")
        assert f'href="{NEW_INVOICE_URL}"' in invoice
        assert 'target="_blank" rel="noopener"' in invoice
        [(note, said)] = [link for link in links if link[1].startswith("Noter la facture")]
        assert said == f"Noter la facture de l'intervention {intervention.number}"
        target = f"{reverse('interventions:status', args=[intervention.number])}#action-invoice"
        assert f'href="{target}"' in note


def test_the_bexio_page_has_no_data_of_ours():
    assert NEW_INVOICE_URL.startswith("https://office.bexio.com/")
    assert "?" not in NEW_INVOICE_URL and "#" not in NEW_INVOICE_URL


def test_only_the_office_reads_the_bexio_link(client, office, bureau, technicien):
    intervention = _completed(bureau, technicien)
    status = reverse("interventions:status", args=[intervention.number])
    assert NEW_INVOICE_URL in office.get(status).content.decode()
    client.force_login(technicien)
    for url in (URL, status, reverse("interventions:detail", args=[intervention.number])):
        assert "office.bexio.com" not in client.get(url).content.decode()


def test_the_button_lands_on_the_invoice_form(office, bureau, technicien):
    intervention = _completed(bureau, technicien)
    page = office.get(reverse("interventions:status", args=[intervention.number])).content.decode()
    assert '<section class="section" aria-labelledby="action-invoice">' in page
    assert 'id="action-invoice"' in page


def test_the_columns_of_the_desktop_review(office, bureau, technicien):
    _completed(bureau, technicien)
    head = _page(office).split("<thead>")[1].split("</thead>")[0]
    names = [re.sub(r"<[^>]+>", "", cell) for cell in re.findall(r"<th[^>]*>(.*?)</th>", head)]
    assert names == ["Numéro", "Date", "Travail et lieu", "Facturer à", *TO_BILL]
    assert '<th scope="col"><span class="visually-hidden">Action</span></th>' in head


def test_work_and_place_share_a_cell(office, bureau, technicien):
    intervention = _completed(bureau, technicien)
    location = intervention.location
    row = _row(_page(office), intervention)
    assert f'<span class="clamp-2">{intervention.title}</span>' in row
    place = f"{location.building.street_line}, {location.place}"
    assert f'<span class="hint" title="{place}">{place}</span>' in row


def test_the_requester_is_read_under_the_bill_to_only_when_different(office, bureau, technicien):
    agency = factories.requester("Régie Facture SA")
    other = _completed(bureau, technicien, invoice_recipient=agency)
    same = _completed(bureau, technicien)
    page = _page(office)
    row = _row(page, other)
    assert '<span class="clamp-2">Régie Facture SA</span>' in row
    assert f'<span class="hint">Demandeur : {other.requester.name}</span>' in row
    row = _row(page, same)
    assert f'<span class="clamp-2">{same.requester.name}</span>' in row
    assert "Demandeur :" not in row


def test_the_tab_says_how_many_wait(office, bureau, technicien):
    tabs = _page(office).split('<nav class="tabs')[1].split("</nav>")[0]
    assert ">À facturer<" in tabs
    _completed(bureau, technicien)
    _completed(bureau, technicien)
    tabs = _page(office).split('<nav class="tabs')[1].split("</nav>")[0]
    assert ">À facturer (2)<" in tabs
