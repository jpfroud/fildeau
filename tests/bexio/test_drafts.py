"""US2 : préparer le brouillon d'une intervention dans bexio (FR-020 à FR-027 ; R7, R8)."""

import threading
from datetime import date, time
from decimal import Decimal
from html import unescape

import pytest
from django.db import connection as db
from django.urls import reverse
from django.utils import timezone

from apps.bexio import drafts
from apps.bexio.client import BexioError
from apps.bexio.connection import set_article
from apps.bexio.models import Connection, ContactLink, Draft, DraftState
from apps.core.models import AuditEntry
from apps.interventions.models import Intervention, MaterialLine, Status, TimeEntry
from tests import factories
from tests.bexio.helpers import connect
from tests.bexio_fake import _json

pytestmark = pytest.mark.django_db
MONDAY = date(2026, 12, 14)


@pytest.fixture
def linked(bexio_on, bexio_fake, direction):
    connection = connect(bexio_fake, direction)
    set_article(direction, connection, bexio_fake.articles[501])
    return Connection.objects.get()


@pytest.fixture
def done(bureau, technicien):
    """Intervention terminée : 2 h 30 saisies, deux lignes de matériel, une retirée."""
    item = factories.planned(bureau, [technicien], MONDAY)
    TimeEntry.objects.create(
        intervention=item,
        worker=technicien,
        entered_by=technicien,
        day=MONDAY,
        start_time=time(8),
        end_time=time(10, 30),
    )
    for label in ('Joint 1/2"', "Robinet & raccord <laiton>"):
        MaterialLine.objects.create(
            intervention=item, quantity=Decimal("2"), unit="pce", label=label, added_by=technicien
        )
    MaterialLine.objects.create(
        intervention=item,
        quantity=1,
        unit="pce",
        label="Retiré",
        added_by=technicien,
        removed_by=technicien,
        removed_at=item.created_at,
    )
    factories.force_status(item, Status.TERMINEE)
    return Intervention.objects.get(pk=item.pk)


def relate(requester, fake, connection, bureau):
    contact = next(iter(fake.contacts.values()))
    ContactLink.objects.create(
        requester=requester,
        company_id=connection.company_id,
        contact_id=contact["id"],
        contact_nr=contact["nr"],
        contact_name=contact["name_1"],
        linked_by=bureau,
        linked_at=timezone.now(),
    )
    return contact


def url(item):
    return reverse("bexio:intervention_draft", args=[item.number])


def test_the_draft_has_the_right_lines_and_contact_and_no_price_from_fildeau(
    linked, bexio_fake, login_client, bureau, done
):
    contact = relate(done.bill_to, bexio_fake, linked, bureau)
    client = login_client(bureau)
    response = client.post(url(done))
    assert response.status_code == 302
    assert response["Location"] == f"{reverse('billing:to_invoice')}#i-{done.number}"
    # Le retour mène à la ligne : sa note porte l'ancre (QA du kit, 22.12.2026).
    page = client.get(response["Location"]).content.decode()
    assert f'id="i-{done.number}"' in page and "par Basile Bureau" in page
    body = bexio_fake.seen("/2.0/kb_invoice", "POST")[0].json
    assert body["contact_id"] == contact["id"] and body["user_id"] == 3
    assert body["api_reference"] == f"fildeau-i{done.pk}-1"
    recall, hours, *material = body["positions"]
    assert recall["type"] == "KbPositionText" and done.number in recall["text"]
    assert "14.12.2026" in recall["text"]
    assert hours == {
        "type": "KbPositionArticle",
        "article_id": 501,
        "amount": "2.50",
        "unit_id": 2,
        "unit_price": "105.00",
        "tax_id": 16,
    }
    assert [line["text"] for line in material] == [
        '2 pce Joint 1/2"',
        "2 pce Robinet & raccord <laiton>",
    ]
    draft = Draft.objects.get()
    assert draft.state == DraftState.DRAFT and draft.document_nr.startswith("RE-")
    assert draft.sent == {
        "minutes": 150,
        "material": 2,
        "material_digest": draft.sent["material_digest"],
        "recipient": done.bill_to.pk,
    }
    entry = AuditEntry.objects.get(action="bexio.draft")
    assert entry.new_value == draft.document_nr and "105" not in str(entry.__dict__)


def test_long_texts_are_cut_and_more_than_150_lines_fold_into_one(
    linked, bexio_fake, login_client, bureau, done, technicien
):
    relate(done.bill_to, bexio_fake, linked, bureau)
    MaterialLine.objects.filter(intervention=done).update(label="x" * 200)
    for _ in range(160):
        MaterialLine.objects.create(
            intervention=done, quantity=1, unit="pce", label="Coude", added_by=technicien
        )
    plan = drafts.intervention_plan(done)
    plan.recall = "R" * 1500
    lines = drafts.positions(plan, bexio_fake.articles[501])
    assert len(lines) == 150
    assert len(lines[0]["text"]) == 1000 and lines[0]["text"].endswith("…")
    assert lines[-1]["text"].startswith("… et 15 autres lignes")


def test_refusals_are_clear_and_create_nothing(
    linked, bexio_fake, login_client, bureau, done, direction
):
    client = login_client(bureau)
    page = client.get(url(done)).content.decode()
    assert "n'est relié à aucun contact bexio" in page
    assert reverse("bexio:contact_search", args=[done.bill_to.pk]) in page
    client.post(url(done))
    assert not bexio_fake.seen("/2.0/kb_invoice", "POST") and not Draft.objects.exists()
    relate(done.bill_to, bexio_fake, linked, bureau)
    Connection.objects.update(labour_article_id=None)
    response = client.post(url(done), follow=True)
    assert "Aucun article de main-d'œuvre" in unescape(response.content.decode())
    set_article(direction, linked, bexio_fake.articles[501])
    del bexio_fake.articles[501]
    response = client.post(url(done), follow=True)
    assert "n'existe plus dans bexio" in unescape(response.content.decode())
    assert not bexio_fake.seen("/2.0/kb_invoice", "POST")
    Intervention.objects.filter(pk=done.pk).update(status=Status.EN_COURS)
    assert client.post(url(done)).status_code in (302, 404)
    assert not bexio_fake.seen("/2.0/kb_invoice", "POST")


def test_nothing_to_bill_gives_the_recall_line_alone_and_says_so(
    linked, bexio_fake, login_client, bureau, technicien
):
    item = factories.planned(bureau, [technicien], MONDAY)
    factories.force_status(item, Status.TERMINEE)
    relate(item.bill_to, bexio_fake, linked, bureau)
    response = login_client(bureau).post(url(item), follow=True)
    assert "sans heure ni matériel" in unescape(response.content.decode())
    positions = bexio_fake.seen("/2.0/kb_invoice", "POST")[0].json["positions"]
    assert len(positions) == 1 and positions[0]["type"] == "KbPositionText"


def test_two_clicks_and_a_lost_answer_never_make_two_drafts(
    linked, bexio_fake, login_client, bureau, done
):
    relate(done.bill_to, bexio_fake, linked, bureau)
    client = login_client(bureau)
    bexio_fake.lose_next_create = True
    client.post(url(done))
    pending = Draft.objects.get()
    assert pending.state == DraftState.PENDING and pending.claimed_until is None
    client.post(url(done))
    client.post(url(done))
    assert len(bexio_fake.invoices) == 1
    assert len(bexio_fake.seen("/2.0/kb_invoice", "POST")) == 1
    draft = Draft.objects.get()
    assert draft.state == DraftState.DRAFT and draft.bexio_id in bexio_fake.invoices


def test_a_search_answer_of_the_wrong_shape_never_makes_a_second_draft(
    linked, bexio_fake, login_client, bureau, done, monkeypatch
):
    """Revue GStack du lot F13 : après une réponse perdue, une recherche qui rend un objet au lieu
    d'une liste est illisible ; elle n'est jamais lue comme « rien trouvé »."""
    relate(done.bill_to, bexio_fake, linked, bureau)
    client = login_client(bureau)
    bexio_fake.lose_next_create = True
    client.post(url(done))
    assert len(bexio_fake.invoices) == 1  # créée dans bexio, réponse perdue
    answer = bexio_fake._api

    def search_as_object(method, path, payload):
        if path == "/2.0/kb_invoice/search":
            return _json(200, {"error": "inattendu"})
        return answer(method, path, payload)

    monkeypatch.setattr(bexio_fake, "_api", search_as_object)
    page = client.post(url(done), follow=True)
    assert "La réponse de bexio est illisible." in unescape(page.content.decode())
    assert len(bexio_fake.invoices) == 1
    assert len(bexio_fake.seen("/2.0/kb_invoice", "POST")) == 1
    pending = Draft.objects.get()
    assert pending.state == DraftState.PENDING and pending.claimed_until is None


def test_a_claim_in_progress_turns_the_second_person_away(
    linked, bexio_fake, bureau, done, direction
):
    relate(done.bill_to, bexio_fake, linked, bureau)
    plan = drafts.intervention_plan(done)
    drafts._claim(plan, linked, bureau)
    with pytest.raises(drafts.DraftRefused, match="déjà en cours"):
        drafts.prepare(drafts.intervention_plan(done), connection=linked, actor=direction)
    assert not bexio_fake.seen("/2.0/kb_invoice", "POST")


def test_a_draft_prepared_in_another_bexio_company_is_never_reused(
    linked, bexio_fake, login_client, bureau, done
):
    """Le modèle le promet : une autre entreprise ne reprend jamais un brouillon de la première
    (revue GStack du lot F13)."""
    relate(done.bill_to, bexio_fake, linked, bureau)
    client = login_client(bureau)
    bexio_fake.lose_next_create = True
    client.post(url(done))
    # La Direction relie ensuite une autre entreprise, et le bureau y relie le destinataire.
    other = linked.company_id + 1
    Connection.objects.update(company_id=other)
    ContactLink.objects.update(company_id=other)
    page = client.post(url(done), follow=True)
    assert drafts.OTHER_COMPANY in unescape(page.content.decode())
    assert len(bexio_fake.seen("/2.0/kb_invoice", "POST")) == 1
    pending = Draft.objects.get()
    assert pending.state == DraftState.PENDING and pending.company_id == linked.company_id


def test_an_article_read_without_identifier_creates_nothing_and_frees_the_line(
    linked, bexio_fake, login_client, bureau, done
):
    """Revue GStack du lot F13 : l'article relu sans identifiant est illisible, jamais une 500."""
    relate(done.bill_to, bexio_fake, linked, bureau)
    del bexio_fake.articles[501]["id"]
    page = login_client(bureau).post(url(done), follow=True)
    assert "La réponse de bexio est illisible." in unescape(page.content.decode())
    assert not bexio_fake.invoices
    pending = Draft.objects.get()
    assert pending.state == DraftState.PENDING and pending.claimed_until is None


@pytest.mark.django_db(transaction=True)
def test_two_people_at_the_same_moment_make_one_draft(bexio_on, bexio_fake, direction, bureau):
    connection = connect(bexio_fake, direction)
    set_article(direction, connection, bexio_fake.articles[501])
    connection = Connection.objects.get()
    item = factories.intervention(bureau)
    factories.force_status(item, Status.TERMINEE)
    item = Intervention.objects.get(pk=item.pk)
    relate(item.bill_to, bexio_fake, connection, bureau)
    start = threading.Barrier(2)
    outcomes = []

    def prepare(actor):
        try:
            start.wait()
            drafts.prepare(drafts.intervention_plan(item), connection=connection, actor=actor)
            outcomes.append("ok")
        except (drafts.DraftRefused, BexioError) as error:
            outcomes.append(str(error))
        finally:
            db.close()

    threads = [threading.Thread(target=prepare, args=(user,)) for user in (bureau, direction)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(outcomes)[0] != "ok" or outcomes.count("ok") == 1
    assert len(bexio_fake.invoices) == 1
    assert Draft.objects.count() == 1


def test_changes_after_preparation_are_flagged_not_rewritten(
    linked, bexio_fake, login_client, bureau, done, technicien
):
    relate(done.bill_to, bexio_fake, linked, bureau)
    client = login_client(bureau)
    client.post(url(done))
    MaterialLine.objects.create(
        intervention=done, quantity=1, unit="m", label="Tube", added_by=technicien
    )
    page = client.get(url(done)).content.decode()
    assert "Modifiée depuis la préparation" in page and "matériel" in page
    assert len(bexio_fake.seen("/2.0/kb_invoice", "POST")) == 1


def test_the_reference_can_still_be_typed_by_hand(linked, bexio_fake, login_client, bureau, done):
    relate(done.bill_to, bexio_fake, linked, bureau)
    client = login_client(bureau)
    client.post(url(done))
    response = client.post(
        reverse("interventions:status", args=[done.number]),
        {"action": "invoice", "invoice-version": done.version, "invoice-reference": "RE-MAIN-1"},
    )
    assert response.status_code == 302
    done.refresh_from_db()
    assert done.status == Status.FACTUREE and done.invoice_ref == "RE-MAIN-1"


def test_technician_gets_403(linked, login_client, technicien, done):
    assert login_client(technicien).get(url(done)).status_code == 403
    assert login_client(technicien).post(url(done)).status_code == 403
