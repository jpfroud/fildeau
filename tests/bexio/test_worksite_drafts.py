"""US5 : la facture d'un chantier terminé (FR-020, FR-022 à FR-025, FR-030 ; R8 ; RV2)."""

import json
from datetime import date
from decimal import Decimal
from html import unescape

import pytest
from django.db import connection as db
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.bexio import drafts, sync
from apps.bexio.connection import set_article
from apps.bexio.models import Connection, ContactLink, Draft, DraftProblem, DraftState
from apps.core.models import AuditEntry
from apps.interventions import extensions
from apps.worksites import boxes, services
from apps.worksites.models import Deposit, ExtraWork, ExtraWorkState, Worksite
from tests.bexio.helpers import connect
from tests.worksites import make

pytestmark = pytest.mark.django_db
DEPOSIT_AMOUNT = Decimal("3712.45")
# Dates fixes : aucun essai ne dépend du jour où il tourne.
STEP_DAY = date(2026, 12, 14)
DEPOSIT_DAY = date(2026, 12, 11)
TO_INVOICE = reverse("billing:to_invoice")


@pytest.fixture
def linked(bexio_on, bexio_fake, direction):
    connection = connect(bexio_fake, direction)
    set_article(direction, connection, bexio_fake.articles[501])
    return Connection.objects.get()


def finished_site(actor, *, name="Villa des Essais"):
    site = make.worksite(actor, name=name)
    make.finish(make.step(site, actor, start=STEP_DAY), actor)
    return Worksite.objects.get(pk=site.pk)


def work(site, actor, text, state, *, removed=False):
    now = timezone.now()
    return ExtraWork.objects.create(
        worksite=site,
        text=text,
        author=actor,
        state=state,
        classified_by=None if state == ExtraWorkState.TO_CLASSIFY else actor,
        classified_at=None if state == ExtraWorkState.TO_CLASSIFY else now,
        removed_at=now if removed else None,
        removed_by=actor if removed else None,
    )


def deposit(site, actor, *, reference="AC-777", day=DEPOSIT_DAY, removed=False):
    now = timezone.now()
    return Deposit.objects.create(
        worksite=site,
        amount=DEPOSIT_AMOUNT,
        date=day,
        reference=reference,
        created_by=actor,
        removed_at=now if removed else None,
        removed_by=actor if removed else None,
    )


@pytest.fixture
def site(bureau):
    """Chantier terminé : deux travaux à facturer (un retiré en plus), un non facturable, un à
    classer ; un acompte enregistré et un retiré."""
    found = finished_site(bureau)
    work(found, bureau, "Vanne d'arrêt remplacée", ExtraWorkState.BILLABLE)
    work(found, bureau, "Siphon <laiton> & joint", ExtraWorkState.BILLABLE)
    work(found, bureau, "Travail retiré", ExtraWorkState.BILLABLE, removed=True)
    work(found, bureau, "Geste offert", ExtraWorkState.NOT_BILLABLE)
    work(found, bureau, "Pas encore classé", ExtraWorkState.TO_CLASSIFY)
    deposit(found, bureau)
    deposit(found, bureau, reference="AC-RETIRÉ", removed=True)
    return found


def relate(requester, fake, connection, bureau):
    contact = next(iter(fake.contacts.values()))
    ContactLink.objects.get_or_create(
        requester=requester,
        defaults={
            "company_id": connection.company_id,
            "contact_id": contact["id"],
            "contact_nr": contact["nr"],
            "linked_by": bureau,
            "linked_at": timezone.now(),
        },
    )
    return contact


def url(found):
    return reverse("bexio:worksite_draft", args=[found.number])


def text(response) -> str:
    return unescape(response.content.decode())


def test_the_worksite_draft_has_the_client_the_works_to_invoice_and_the_deposits(
    linked, bexio_fake, login_client, bureau, site
):
    contact = relate(site.requester, bexio_fake, linked, bureau)
    response = login_client(bureau).post(url(site))
    assert response["Location"] == f"{TO_INVOICE}#c-{site.number}"
    body = bexio_fake.seen("/2.0/kb_invoice", "POST")[0].json
    assert body["contact_id"] == contact["id"] and body["api_reference"] == f"fildeau-c{site.pk}-1"
    assert body["title"] == f"Chantier {site.number}"
    lines = [line["text"] for line in body["positions"]]
    assert {line["type"] for line in body["positions"]} == {"KbPositionText"}
    assert lines == [
        f"Chantier {site.number} · Villa des Essais · devis {make.QUOTE_REFERENCE}",
        "Travail supplémentaire : Vanne d'arrêt remplacée",
        "Travail supplémentaire : Siphon <laiton> & joint",
        "Acompte du 11.12.2026, réf. AC-777",
    ]
    sent = json.dumps(body)
    for amount in ("3712", "3 712", "3'712", *make.QUOTE_AMOUNT_TEXTS):
        assert amount not in sent
    draft = Draft.objects.get()
    assert draft.worksite == site and draft.state == DraftState.DRAFT
    assert draft.sent["extras"] == 2 and draft.sent["deposits"] == 1
    assert draft.sent["recipient"] == site.requester_id
    entry = AuditEntry.objects.get(action="bexio.draft")
    assert (entry.object_type, entry.object_id) == ("worksite", str(site.pk))


def test_the_page_says_what_will_leave_without_hours(
    linked, bexio_fake, login_client, bureau, site
):
    relate(site.requester, bexio_fake, linked, bureau)
    page = text(login_client(bureau).get(url(site)))
    assert "Ce qui partira dans bexio" in page and make.CLIENT in page
    assert "Travail supplémentaire : Vanne d'arrêt remplacée" in page
    assert "Geste offert" not in page and "Pas encore classé" not in page
    assert "Heures facturables" not in page and "Préparer dans bexio" in page
    assert "AC-RETIRÉ" not in page and "3712" not in page


def test_finished_worksites_show_prepare_then_the_draft_and_what_changed(
    linked, bexio_fake, login_client, bureau, site
):
    relate(site.requester, bexio_fake, linked, bureau)
    office = login_client(bureau)
    page = text(office.get(TO_INVOICE))
    assert url(site) in page and "Préparer dans bexio" in page
    office.post(url(site))
    draft = Draft.objects.get()
    page = text(office.get(TO_INVOICE))
    assert f"Brouillon n° {draft.document_nr} du" in page and f'id="c-{site.number}"' in page
    sheet = office.get(reverse("worksites:detail", args=[site.number])).content.decode()
    assert f"Brouillon n° {draft.document_nr} du" in unescape(sheet)  # sur la fiche aussi (R21-4)
    assert (
        "par Basile Bureau" in page and "par bureau.test" not in page
    )  # le nom, pas l'identifiant
    assert "Modifiée depuis la préparation" not in page
    work(site, bureau, "Robinet ajouté après coup", ExtraWorkState.BILLABLE)
    deposit(site, bureau, reference="AC-2", day=date(2026, 12, 18))
    page = text(office.get(TO_INVOICE))
    signal = "Modifiée depuis la préparation du brouillon\N{NO-BREAK SPACE}: "
    assert f"{signal}travaux supplémentaires, acomptes" in page


def test_two_clicks_make_one_draft(linked, bexio_fake, login_client, bureau, site):
    relate(site.requester, bexio_fake, linked, bureau)
    office = login_client(bureau)
    office.post(url(site))
    again = text(office.post(url(site), follow=True))
    draft = Draft.objects.get()
    assert f"Déjà préparée dans bexio : brouillon n° {draft.document_nr}." in again
    assert len(bexio_fake.invoices) == 1


def test_only_a_finished_worksite_is_prepared(linked, bexio_fake, login_client, bureau):
    running = make.worksite(bureau, name="Villa en cours")
    relate(running.requester, bexio_fake, linked, bureau)
    office = login_client(bureau)
    refused = text(office.post(url(running), follow=True))
    assert "Seul un chantier terminé, ni annulé ni facturé, se prépare dans bexio." in refused
    invoiced = finished_site(bureau, name="Villa facturée")
    services.set_invoice(invoiced, "FA-MAIN", actor=bureau)
    page = text(office.get(url(invoiced)))
    assert ">Préparer dans bexio</button>" not in page and "ni annulé ni facturé" in page
    with pytest.raises(drafts.DraftRefused):
        drafts.prepare(drafts.worksite_plan(invoiced), connection=linked, actor=bureau)
    assert not bexio_fake.invoices and not Draft.objects.exists()


def test_reading_an_issued_invoice_marks_the_worksite_invoiced(
    linked, bexio_fake, bureau, direction, site
):
    relate(site.requester, bexio_fake, linked, bureau)
    draft = drafts.prepare(drafts.worksite_plan(site), connection=linked, actor=direction)
    bexio_fake.set_status(draft.bexio_id, 9)
    result = sync.run(sync.NIGHT)
    site.refresh_from_db()
    draft.refresh_from_db()
    assert site.invoice_reference == draft.document_nr and site.invoiced_by == direction
    assert draft.state == DraftState.INVOICED and (result.invoiced, result.problems) == (1, 0)
    assert AuditEntry.objects.get(action="bexio.invoiced").actor is None


def test_a_cancelled_worksite_with_a_draft_is_flagged(linked, bexio_fake, bureau, site):
    relate(site.requester, bexio_fake, linked, bureau)
    draft = drafts.prepare(drafts.worksite_plan(site), connection=linked, actor=bureau)
    services.cancel(site, actor=bureau)
    sync.run(sync.NIGHT)
    draft.refresh_from_db()
    assert draft.problem == DraftProblem.STATUS_DIFFERS and draft.state == DraftState.DRAFT


def page_queries(client):
    with CaptureQueriesContext(db) as queries:
        response = client.get(TO_INVOICE)
    assert response.status_code == 200
    return response.content.decode(), len(queries)


def test_at_most_three_more_queries_with_worksites_and_interventions(
    linked, bexio_fake, login_client, bureau, monkeypatch
):
    office = login_client(bureau)
    for rank in range(3):
        found = finished_site(bureau, name=f"Villa n° {rank}")
        work(found, bureau, f"Travail n° {rank}", ExtraWorkState.BILLABLE)
        deposit(found, bureau, reference=f"AC-{rank}")
        relate(found.requester, bexio_fake, linked, bureau)
        office.post(url(found), follow=True)
    finished_site(bureau, name="Villa sans brouillon")
    page, with_bexio = page_queries(office)
    assert page.count('class="bx-draft"') == 3
    monkeypatch.setattr(extensions, "_invoice_notes", [])
    monkeypatch.setattr(extensions, "_invoice_headers", [])
    monkeypatch.setattr(boxes, "_invoice_notes", [])
    _page, without = page_queries(office)
    assert with_bexio - without <= 3


def test_a_deposit_added_after_the_draft_is_to_check_once_invoiced(
    linked, bexio_fake, bureau, site, login_client
):
    """D-889 : comme pour une intervention ; un travail noté après reste à facturer (D-673)."""
    relate(site.requester, bexio_fake, linked, bureau)
    draft = drafts.prepare(drafts.worksite_plan(site), connection=linked, actor=bureau)
    work(site, bureau, "Noté après", ExtraWorkState.BILLABLE)
    bexio_fake.set_status(draft.bexio_id, 9)
    sync.run(sync.NIGHT)
    draft.refresh_from_db()
    assert (draft.state, draft.problem) == (DraftState.INVOICED, "")

    other = finished_site(bureau, name="Villa suivante")
    relate(other.requester, bexio_fake, linked, bureau)
    draft = drafts.prepare(drafts.worksite_plan(other), connection=linked, actor=bureau)
    deposit(other, bureau, reference="AC-888")
    bexio_fake.set_status(draft.bexio_id, 9)
    sync.run(sync.NIGHT)
    draft.refresh_from_db()
    assert (draft.state, draft.problem) == (DraftState.INVOICED, DraftProblem.MODIFIED)
    office, seen = login_client(bureau), reverse("bexio:worksite_seen", args=[other.number])
    assert seen in text(office.get(TO_INVOICE))
    assert office.post(seen).url == TO_INVOICE
    assert seen not in text(office.get(TO_INVOICE))
