"""bexio suivi jusqu'au bout (recette R21-1 à R21-10, D-840) : la fiche connaît bexio comme la
liste, un essai sans réponse se refait, un écart avec la facture reste dit jusqu'à « C'est vu », et
relier un contact ramène à la facture commencée."""

import re
from datetime import date
from html import unescape

import pytest
from django.urls import reverse

from apps.bexio import drafts, sync
from apps.bexio.connection import set_article
from apps.bexio.models import Connection, ContactLink, Draft, DraftProblem, DraftState
from apps.core.models import AuditEntry
from apps.directory.models import Requester
from apps.interventions.models import Intervention, Status, TimeEntry
from apps.worksites.models import Deposit
from tests import factories
from tests.bexio.helpers import connect
from tests.bexio.test_invoice_notes import finished, prepared
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture
def linked(bexio_on, bexio_fake, direction):
    connection = connect(bexio_fake, direction)
    set_article(direction, connection, bexio_fake.articles[501])
    return Connection.objects.get()


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def text(response) -> str:
    assert response.status_code == 200
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", response.content.decode())).split())


def _sheets(item):
    return [reverse(f"interventions:{name}", args=[item.number]) for name in ("detail", "status")]


def _draft_url(item):
    return reverse("bexio:intervention_draft", args=[item.number])


def test_the_sheet_knows_bexio_like_the_list(linked, bexio_fake, office, bureau, technicien):
    item = finished(bureau, technicien)
    for url in _sheets(item):
        assert f'href="{_draft_url(item)}"' in office.get(url).content.decode()
    draft = prepared(office, bexio_fake, linked, item, bureau)
    for url in _sheets(item):
        page = text(office.get(url))
        assert f"Brouillon bexio n° {draft.document_nr}" in page
        assert "Préparer dans bexio" not in page and "Modifiée depuis" not in page
    Intervention.objects.filter(pk=item.pk).update(counted_minutes=120)
    for url in _sheets(item):
        assert "Modifiée depuis la préparation du brouillon : heures" in text(office.get(url))


def test_the_sheet_says_nothing_of_bexio_before_the_end_nor_without_it(
    linked, office, bureau, technicien
):
    planned = factories.intervention(bureau)
    done = finished(bureau, technicien)
    assert "bexio</a>" not in office.get(_sheets(planned)[0]).content.decode()
    Connection.objects.all().delete()
    assert "Préparer dans bexio" not in text(office.get(_sheets(done)[0]))


def test_bexio_silent_leaves_the_line_to_try_again(linked, bexio_fake, office, bureau, technicien):
    """R21-4 : jamais « Préparation en cours » ni « Déjà préparée » pour rien."""
    item = finished(bureau, technicien)
    link_first = prepared(office, bexio_fake, linked, finished(bureau, technicien), bureau)
    ContactLink.objects.create(
        requester=item.bill_to,
        company_id=linked.company_id,
        contact_id=link_first.contact_id,
        linked_by=bureau,
        linked_at=link_first.prepared_at,
    )
    bexio_fake.mode = "down"
    assert "Rien n'a été créé" in text(office.post(_draft_url(item), follow=True))
    assert Draft.objects.get(intervention=item).state == DraftState.PENDING
    page = text(office.get(reverse("billing:to_invoice")))
    assert "Préparer dans bexio à réessayer" in page and "Préparation en cours" not in page
    page = text(office.get(_draft_url(item)))
    assert "À réessayer" in page and "Déjà préparée" not in page
    bexio_fake.mode = "ok"
    office.post(_draft_url(item))
    assert Draft.objects.get(intervention=item).state == DraftState.DRAFT


def _invoiced_after_a_change(office, fake, linked, bureau, technicien):
    item = finished(bureau, technicien)
    draft = prepared(office, fake, linked, item, bureau)
    Intervention.objects.filter(pk=item.pk).update(counted_minutes=120)
    fake.set_status(draft.bexio_id, 8)
    return item, draft


def test_hours_changed_before_the_invoice_stay_to_check(
    linked, bexio_fake, office, login_client, bureau, technicien
):
    """R21-3 : 1 h au brouillon, 2 h à facturer, facture finie telle quelle dans bexio."""
    item, draft = _invoiced_after_a_change(office, bexio_fake, linked, bureau, technicien)
    page = text(office.post(reverse("bexio:refresh"), follow=True))
    assert "1 brouillon relu, 1 facture passée « Facturée », 1 point à vérifier" in page
    assert "Modifiée après le brouillon" in page and item.number in page
    item.refresh_from_db()
    assert item.status == Status.FACTUREE
    sheet = _sheets(item)[0]
    assert "Facturée 1 h, durée à facturer 2 h." in text(office.get(sheet))
    # Relue la nuit d'après : l'écart est toujours là, compté une seule fois.
    assert sync.run(sync.NIGHT).problems == 0
    assert "durée à facturer 2 h." in text(office.get(sheet))
    seen = reverse("bexio:intervention_seen", args=[item.number])
    assert login_client(technicien).post(seen).status_code == 403
    assert Draft.objects.get(pk=draft.pk).problem == DraftProblem.MODIFIED
    assert office.post(seen).url == sheet
    assert "durée à facturer 2 h." not in text(office.get(sheet))
    assert "À vérifier dans bexio" not in text(office.get(reverse("billing:to_invoice")))
    assert AuditEntry.objects.filter(action="bexio.seen", actor=bureau).count() == 1
    office.post(seen)
    assert AuditEntry.objects.filter(action="bexio.seen").count() == 1
    sync.run(sync.NIGHT)
    assert Draft.objects.get(pk=draft.pk).problem == ""


def test_the_count_says_drafts_not_every_reading(linked, bexio_fake, office, bureau, technicien):
    """R21-9 : un acompte rapproché n'est pas un brouillon."""
    prepared(office, bexio_fake, linked, finished(bureau, technicien), bureau)
    invoice = bexio_fake.add_invoice(document_nr="AC-1", status=9, total="100.00")
    site = make.worksite(bureau)
    Deposit.objects.create(
        worksite=site,
        amount=100,
        date=date(2026, 12, 14),
        reference=invoice["document_nr"],
        created_by=bureau,
    )
    page = text(office.post(reverse("bexio:refresh"), follow=True))
    assert "1 brouillon relu," in page


@pytest.mark.parametrize("way", ["create", "link"])
def test_once_linked_back_to_the_invoice(linked, bexio_fake, office, bureau, technicien, way):
    """R21-2 : « Créer et relier », ou « Relier », ramène à la préparation commencée."""
    item = finished(bureau, technicien)
    page = office.get(_draft_url(item)).content.decode()
    name = "contact_create" if way == "create" else "contact_search"
    url = f"{reverse(f'bexio:{name}', args=[item.bill_to.pk])}?pour={item.number}"
    assert f'href="{url}' in page
    assert f'class="back" href="{_draft_url(item)}"' in office.get(url).content.decode()
    data = {"contact": next(iter(bexio_fake.contacts.values()))["id"]}
    if way == "create":
        data = {"person": "False", "name": "Régie Toute Neuve"}
    assert office.post(url, data).url == _draft_url(item)
    assert "Contact à relier d'abord" not in text(office.get(_draft_url(item)))


def test_an_odd_return_address_leads_to_the_sheet(linked, bexio_fake, office, bureau):
    person = factories.requester(name="Régie Fictive")
    base = reverse("bexio:contact_create", args=[person.pk])
    for odd in ("//ailleurs.example", "https://ailleurs.example/", "../../", "2026", "é"):
        response = office.post(f"{base}?pour={odd}", {"person": "False", "name": f"Neuf {odd}"})
        assert response.url == reverse("directory:requester", args=[person.pk])


def test_the_address_typed_for_bexio_stays_on_the_sheet(linked, bexio_fake, office, bureau):
    """R21-10 : ce que la fiche n'avait pas ; ce qu'elle avait ne change pas (D-023)."""
    person = factories.requester(name="Régie Fictive", phone="022 000 00 01")
    Requester.objects.filter(pk=person.pk).update(address="", email="")
    typed = {
        "person": "False",
        "name": "Régie Fictive SA",
        "street": "Rue des Essais",
        "number": "12",
        "postcode": "1200",
        "city": "Genève",
        "phone": "022 000 00 99",
        "mail": "regie@example.com",
    }
    office.post(reverse("bexio:contact_create", args=[person.pk]), typed)
    person.refresh_from_db()
    assert person.address == "Rue des Essais 12, 1200 Genève"
    assert (person.email, person.phone) == ("regie@example.com", "022 000 00 01")
    assert person.name == "Régie Fictive"


def test_a_plan_without_hours_says_so(linked, bexio_fake, office, bureau, technicien):
    item, _draft = _invoiced_after_a_change(office, bexio_fake, linked, bureau, technicien)
    TimeEntry.objects.filter(intervention=item).delete()
    Intervention.objects.filter(pk=item.pk).update(counted_minutes=None)
    sync.run(sync.NIGHT)
    assert drafts.intervention_plan(Intervention.objects.get(pk=item.pk)).minutes == 0
    assert "Facturée 1 h, durée à facturer sans heures." in text(office.get(_sheets(item)[0]))
