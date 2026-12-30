"""« Facturer » des chantiers (demande du client du 30.12.2026, D-871) : la page « Nouvelle
facture » de bexio, dans un autre onglet, sans rien lui envoyer ; bureau et Direction seulement."""

import re
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.core.bexio_page import NEW_INVOICE_URL
from tests.worksites import make

pytestmark = pytest.mark.django_db

LINK = re.compile(rf'<a [^>]*href="{re.escape(NEW_INVOICE_URL)}"[^>]*>')


@pytest.fixture
def site(bureau):
    return make.worksite(bureau, name="Villa des Acomptes", quote_amount=Decimal("12000"))


def _page(client, name, site) -> str:
    response = client.get(reverse(f"worksites:{name}", args=[site.number]))
    assert response.status_code == 200
    return response.content.decode()


def _links(page: str) -> list[str]:
    found = LINK.findall(page)
    for link in found:
        assert 'target="_blank" rel="noopener"' in link
    return found


@pytest.mark.parametrize("role", ["bureau", "direction"])
def test_the_deposit_screen_leads_to_bexio_outside_its_form(login_client, request, site, role):
    page = _page(login_client(request.getfixturevalue(role)), "deposit_add", site)
    assert len(_links(page)) == 1
    form = page[page.index('<form method="post" class="stack ws-form"') :]
    assert not LINK.search(form[: form.index("</form>")])


def test_the_finance_card_and_the_invoice_card_lead_to_bexio(office, site, bureau):
    page = _page(office, "detail", site)
    card = page[page.index('id="suivi-financier"') :]
    assert len(_links(page)) == 1
    assert card.index("Ajouter un acompte") < LINK.search(card).start()
    make.finish(make.step(site, bureau), bureau)
    page = _page(office, "detail", site)
    card = page[page.index('id="ws-invoice-title"') :]
    assert LINK.search(card[: card.index("</section>")])


def test_nothing_leads_to_bexio_for_a_technician(field, site, bureau, technicien):
    make.step(site, bureau, team=[technicien])
    assert field.get(reverse("worksites:deposit_add", args=[site.number])).status_code == 403
    page = _page(field, "detail", site)
    assert "Villa des Acomptes" in page
    assert "bexio" not in page
