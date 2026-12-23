"""US6 : les devis acceptés proposés à la création d'un chantier (FR-040, FR-041 ; R10, H-10)."""

from datetime import date, timedelta
from decimal import Decimal
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.bexio.connection import set_article
from apps.bexio.models import Connection, ContactLink
from apps.worksites.finance import chf
from apps.worksites.models import Worksite
from tests import factories
from tests.bexio.helpers import connect
from tests.worksites import make

pytestmark = pytest.mark.django_db
QUOTES = reverse("bexio:quotes")
CREATE = reverse("worksites:create")
REFUSED_OFFER = 4


@pytest.fixture
def linked(bexio_on, bexio_fake, direction):
    connection = connect(bexio_fake, direction)
    set_article(direction, connection, bexio_fake.articles[501])
    return Connection.objects.get()


def contact_ids(fake):
    return [contact["id"] for contact in fake.contacts.values()]


def offer(fake, title, *, contact_id, total="12500.00", status=3, day=date(2026, 12, 1)):
    found = fake.add_offer(title, contact_id=contact_id, total=total, status=status)
    found["is_valid_from"] = day.isoformat()
    return found


def text(response) -> str:
    return unescape(response.content.decode())


def quote_url(page, quote) -> str:
    """L'adresse de « Utiliser ce devis » du devis donné."""
    hrefs = [part.split('"')[0] for part in page.split('href="')[1:]]
    return next(href for href in hrefs if href.startswith(CREATE) and quote["document_nr"] in href)


def link_contact(requester, contact_id, connection, actor):
    ContactLink.objects.create(
        requester=requester,
        company_id=connection.company_id,
        contact_id=contact_id,
        contact_nr=str(contact_id),
        linked_by=actor,
        linked_at=timezone.now(),
    )


def test_the_new_worksite_page_loads_the_quotes_after_itself(
    linked, bexio_fake, login_client, bureau
):
    sent = len(bexio_fake.requests)
    page = text(login_client(bureau).get(CREATE))
    assert f'hx-get="{QUOTES}"' in page and 'hx-trigger="load"' in page
    assert len(bexio_fake.requests) == sent


def test_at_most_20_accepted_quotes_not_yet_used_most_recent_first(
    linked, bexio_fake, login_client, bureau
):
    first = contact_ids(bexio_fake)[0]
    start = date(2026, 11, 1)
    for rank in range(23):
        offer(
            bexio_fake, f"Salle de bains n° {rank}", contact_id=first, day=start + timedelta(rank)
        )
    offer(
        bexio_fake, "Devis refusé", contact_id=first, status=REFUSED_OFFER, day=date(2026, 12, 20)
    )
    used = offer(bexio_fake, "Devis déjà utilisé", contact_id=first, day=date(2026, 12, 21))
    make.worksite(bureau, quote_reference=used["document_nr"].lower())
    page = text(login_client(bureau).get(QUOTES))
    shown = [f"Salle de bains n° {rank}" for rank in range(22, 2, -1)]
    positions = [page.index(title + "<") for title in shown]
    assert positions == sorted(positions) and page.count("Utiliser ce devis") == 20
    assert "Salle de bains n° 2<" not in page
    assert "Devis refusé" not in page and "Devis déjà utilisé" not in page
    search = bexio_fake.seen("/2.0/kb_offer/search", "POST")[-1]
    assert search.query == {"limit": "50"}
    assert search.json == [{"field": "kb_item_status_id", "value": 3, "criteria": "="}]


def test_using_a_quote_fills_the_new_worksite_without_saving_anything(
    linked, bexio_fake, login_client, bureau
):
    contact = contact_ids(bexio_fake)[0]
    client = factories.requester(name="Exemple Gérance SA")
    link_contact(client, contact, linked, bureau)
    quote = offer(bexio_fake, "Rénovation de la buanderie", contact_id=contact, total="48763.20")
    office = login_client(bureau)
    page = text(office.get(QUOTES))
    assert "Exemple Gérance SA" in page and chf(Decimal("48763.20")) in page
    url = quote_url(page, quote)
    params = {key: values[-1] for key, values in parse_qs(urlsplit(url).query).items()}
    assert params == {
        "nom": "Rénovation de la buanderie",
        "devis": quote["document_nr"],
        "montant": "48763.20",
        "client": str(client.pk),
    }
    before = Worksite.objects.count()
    form = text(office.get(url))
    assert 'value="Rénovation de la buanderie"' in form
    assert f'value="{quote["document_nr"]}"' in form
    # Le montant repris se lit dans son champ comme un montant enregistré (D-391).
    assert 'value="48\'763.20"' in form
    assert f'value="{client.pk}"' in form
    assert Worksite.objects.count() == before


def test_a_contact_not_linked_is_named_and_proposed(linked, bexio_fake, login_client, bureau):
    """R21-5 : pour qui est ce devis ; son nom est proposé, ou le demandeur du même nom."""
    contact = list(bexio_fake.contacts.values())[1]
    name = " ".join(part for part in (contact["name_1"], contact.get("name_2")) if part)
    quote = offer(bexio_fake, "Colonne d'eau", contact_id=contact["id"])
    office = login_client(bureau)
    page = text(office.get(QUOTES))
    assert f"{name}, contact bexio pas relié : vérifiez le client" in page
    assert "client=" not in quote_url(page, quote)
    assert f'name="requester_name" value="{name}"' in " ".join(
        text(office.get(quote_url(page, quote))).split()
    ) or f'value="{name}"' in text(office.get(quote_url(page, quote)))
    known = factories.requester(name=name)
    assert f"client={known.pk}" in quote_url(text(office.get(QUOTES)), quote)


def test_a_contact_gone_from_bexio_leaves_the_client_to_choose(
    linked, bexio_fake, login_client, bureau
):
    quote = offer(bexio_fake, "Colonne d'eau", contact_id=987654)
    page = text(login_client(bureau).get(QUOTES))
    assert "Contact bexio pas relié : choisissez le client à la main" in page
    assert "client" not in quote_url(page, quote)


def test_bexio_down_says_quotes_are_unavailable_and_the_page_still_works(
    linked, bexio_fake, login_client, bureau
):
    bexio_fake.mode = "down"
    office = login_client(bureau)
    fragment = office.get(QUOTES)
    assert fragment.status_code == 200
    assert "Devis bexio indisponibles pour le moment." in text(fragment)
    assert office.get(CREATE).status_code == 200


def test_without_a_usable_connection_no_quote_is_asked(bexio_on, bexio_fake, login_client, bureau):
    office = login_client(bureau)
    assert f'hx-get="{QUOTES}"' not in text(office.get(CREATE))
    assert text(office.get(QUOTES)).strip() == ""
    assert not bexio_fake.seen("/2.0/kb_offer/search", "POST")


@pytest.mark.parametrize(
    ("total", "contact"),
    [
        ("1e999", None),
        ("123456789012345.00", None),
        ("NaN", None),
        ("-5", None),
        ("12500.00", float("inf")),
    ],
    ids=["exposant", "trop-grand", "non-nombre", "negatif", "client-infini"],
)
def test_odd_quote_values_never_break_the_list(
    linked, bexio_fake, login_client, bureau, total, contact
):
    """Total ou client d'une autre forme (trop grand, non fini, négatif, infini) : le devis reste
    proposé sans montant ni client imposé, jamais une erreur (revue de sécurité du lot F13, C6)."""
    row = offer(bexio_fake, "Devis étrange", contact_id=contact_ids(bexio_fake)[0], total=total)
    if contact is not None:
        row["contact_id"] = contact
    response = login_client(bureau).get(QUOTES)
    assert response.status_code == 200
    page = text(response)
    assert "Devis étrange" in page
    assert "1234567890123" not in page and "e999" not in page
