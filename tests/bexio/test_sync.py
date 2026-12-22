"""US4 : l'état des factures revient tout seul dans Fildeau (FR-030 à FR-034 ; R9 ; RV3, RV5)."""

from datetime import date, timedelta

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.bexio import client, drafts, sync
from apps.bexio.connection import set_article
from apps.bexio.models import Connection, ContactLink, Draft, DraftProblem, DraftState, Problem
from apps.core.models import AuditEntry
from apps.interventions.models import Intervention, Status
from tests import factories
from tests.bexio.helpers import connect

pytestmark = pytest.mark.django_db
MONDAY = date(2026, 12, 14)


@pytest.fixture
def linked(bexio_on, bexio_fake, direction):
    connection = connect(bexio_fake, direction)
    set_article(direction, connection, bexio_fake.articles[501])
    return Connection.objects.get()


def ready(bureau, fake, connection):
    """Intervention terminée et son brouillon préparé dans le faux bexio."""
    item = factories.intervention(bureau)
    factories.force_status(item, Status.TERMINEE)
    item = Intervention.objects.get(pk=item.pk)
    contact = next(iter(fake.contacts.values()))
    ContactLink.objects.get_or_create(
        requester=item.bill_to,
        defaults={
            "company_id": connection.company_id,
            "contact_id": contact["id"],
            "contact_nr": contact["nr"],
            "linked_by": bureau,
            "linked_at": timezone.now(),
        },
    )
    draft = drafts.prepare(drafts.intervention_plan(item), connection=connection, actor=bureau)
    return item, draft


@pytest.mark.parametrize("status", [8, 9, 16, 31])
def test_issued_invoices_make_the_intervention_invoiced(linked, bexio_fake, bureau, status):
    item, draft = ready(bureau, bexio_fake, linked)
    bexio_fake.set_status(draft.bexio_id, status)
    result = sync.run(sync.NIGHT)
    item.refresh_from_db()
    draft.refresh_from_db()
    assert (item.status, item.invoice_ref) == (Status.FACTUREE, draft.document_nr)
    assert draft.state == DraftState.INVOICED and draft.invoiced_at is not None
    assert (result.read, result.invoiced, result.problems) == (1, 1, 0)
    assert AuditEntry.objects.get(action="bexio.invoiced").actor is None
    assert Connection.objects.get().last_sync_at is not None


def test_a_draft_still_a_draft_changes_nothing(linked, bexio_fake, bureau):
    item, draft = ready(bureau, bexio_fake, linked)
    sync.run(sync.NIGHT)
    item.refresh_from_db()
    draft.refresh_from_db()
    assert item.status == Status.TERMINEE and draft.state == DraftState.DRAFT
    assert draft.bexio_status == 7 and draft.read_at is not None and draft.problem == ""


def test_cancelled_or_deleted_drafts_are_flagged_and_free_the_place(linked, bexio_fake, bureau):
    first, cancelled = ready(bureau, bexio_fake, linked)
    _second, deleted = ready(bureau, bexio_fake, linked)
    bexio_fake.set_status(cancelled.bexio_id, 19)
    bexio_fake.delete_invoice(deleted.bexio_id)
    result = sync.run(sync.NIGHT)
    cancelled.refresh_from_db()
    deleted.refresh_from_db()
    assert (cancelled.state, cancelled.problem) == (DraftState.CANCELLED, DraftProblem.CANCELLED)
    assert (deleted.state, deleted.problem) == (DraftState.DELETED, DraftProblem.DELETED)
    assert result.problems == 2
    again = drafts.prepare(drafts.intervention_plan(first), connection=linked, actor=bureau)
    assert again.attempt == 2 and again.api_reference == f"fildeau-i{first.pk}-2"


def test_a_reference_typed_by_hand_is_kept_and_a_difference_flagged(linked, bexio_fake, bureau):
    item, draft = ready(bureau, bexio_fake, linked)
    factories.force_status(item, Status.FACTUREE, invoice_ref="FA-MAIN")
    bexio_fake.set_status(draft.bexio_id, 9)
    sync.run(sync.NIGHT)
    item.refresh_from_db()
    draft.refresh_from_db()
    assert item.invoice_ref == "FA-MAIN"
    assert (draft.state, draft.problem) == (DraftState.INVOICED, DraftProblem.REFERENCE_DIFFERS)


def test_a_reverted_invoice_is_flagged_and_nothing_else_changes(linked, bexio_fake, bureau):
    item, draft = ready(bureau, bexio_fake, linked)
    bexio_fake.set_status(draft.bexio_id, 9)
    sync.run(sync.NIGHT)
    bexio_fake.set_status(draft.bexio_id, 7)
    sync.run(sync.NIGHT)
    item.refresh_from_db()
    draft.refresh_from_db()
    assert item.status == Status.FACTUREE
    assert (draft.state, draft.problem) == (DraftState.INVOICED, DraftProblem.REVERTED)
    bexio_fake.set_status(draft.bexio_id, 9)
    sync.run(sync.NIGHT)
    draft.refresh_from_db()
    assert draft.problem == ""


def test_a_number_already_used_is_invoiced_anyway_and_flagged(linked, bexio_fake, bureau):
    item, draft = ready(bureau, bexio_fake, linked)
    other = factories.intervention(bureau)
    factories.force_status(other, Status.FACTUREE, invoice_ref=draft.document_nr.lower())
    bexio_fake.set_status(draft.bexio_id, 9)
    sync.run(sync.NIGHT)
    item.refresh_from_db()
    draft.refresh_from_db()
    assert item.status == Status.FACTUREE
    assert draft.problem == DraftProblem.REFERENCE_DUPLICATE


@pytest.mark.parametrize("status", [Status.ANNULEE, Status.NON_FACTURABLE])
def test_a_closed_intervention_is_flagged_and_never_changed(linked, bexio_fake, bureau, status):
    item, draft = ready(bureau, bexio_fake, linked)
    factories.force_status(item, status)
    sync.run(sync.NIGHT)
    draft.refresh_from_db()
    assert draft.problem == DraftProblem.STATUS_DIFFERS
    bexio_fake.set_status(draft.bexio_id, 9)
    sync.run(sync.NIGHT)
    item.refresh_from_db()
    draft.refresh_from_db()
    assert item.status == status and item.invoice_ref == ""
    assert (draft.state, draft.problem) == (DraftState.DRAFT, DraftProblem.STATUS_DIFFERS)


def test_abandoned_lines_are_searched_by_their_reference(linked, bexio_fake, bureau):
    item, _draft = ready(bureau, bexio_fake, linked)
    adopted = Draft.objects.get()
    Draft.objects.filter(pk=adopted.pk).update(
        state=DraftState.PENDING, bexio_id=None, document_nr="", claimed_until=None
    )
    single = factories.intervention(bureau)
    lone = Draft.objects.create(
        intervention=single,
        api_reference=f"fildeau-i{single.pk}-1",
        company_id=linked.company_id,
        state=DraftState.PENDING,
        prepared_by=bureau,
        prepared_at=timezone.now(),
    )
    double = factories.intervention(bureau)
    twice = Draft.objects.create(
        intervention=double,
        api_reference=f"fildeau-i{double.pk}-1",
        company_id=linked.company_id,
        state=DraftState.PENDING,
        claimed_until=timezone.now() - timedelta(minutes=5),
        prepared_by=bureau,
        prepared_at=timezone.now(),
    )
    bexio_fake.add_invoice(api_reference=twice.api_reference)
    bexio_fake.add_invoice(api_reference=twice.api_reference)
    sync.run(sync.NIGHT)
    adopted.refresh_from_db()
    lone.refresh_from_db()
    twice.refresh_from_db()
    assert adopted.state == DraftState.DRAFT and adopted.bexio_id in bexio_fake.invoices
    assert lone.state == DraftState.PENDING and lone.claimed_until is None
    assert (twice.state, twice.problem) == (DraftState.DRAFT, DraftProblem.DUPLICATE)
    assert len(bexio_fake.seen("/2.0/kb_invoice", "POST")) == 1


def test_a_claim_in_progress_is_left_alone(linked, bexio_fake, bureau):
    item = factories.intervention(bureau)
    held = Draft.objects.create(
        intervention=item,
        api_reference=f"fildeau-i{item.pk}-1",
        company_id=linked.company_id,
        state=DraftState.PENDING,
        claimed_until=timezone.now() + timedelta(seconds=30),
        prepared_by=bureau,
        prepared_at=timezone.now(),
    )
    sync.run(sync.NIGHT)
    assert not bexio_fake.seen("/2.0/kb_invoice/search", "POST")
    held.refresh_from_db()
    assert held.state == DraftState.PENDING


def test_a_failure_during_the_pass_changes_nothing(linked, bexio_fake, bureau):
    item, draft = ready(bureau, bexio_fake, linked)
    bexio_fake.set_status(draft.bexio_id, 9)
    bexio_fake.mode = "down"
    read_before = draft.read_at
    result = sync.run(sync.NIGHT)
    item.refresh_from_db()
    draft.refresh_from_db()
    assert result.state == "stopped" and item.status == Status.TERMINEE
    assert draft.state == DraftState.DRAFT and draft.read_at == read_before
    assert result.line() == "RESULT bexio read=0 invoiced=0 problems=0"
    assert Connection.objects.get().last_sync_at is None


def test_a_reading_of_the_wrong_shape_stops_the_pass_and_changes_nothing(
    linked, bexio_fake, bureau
):
    """Une liste au lieu d'une facture est illisible, jamais lue comme « rien » (revue GStack)."""
    item, draft = ready(bureau, bexio_fake, linked)
    bexio_fake.set_status(draft.bexio_id, 9)
    bexio_fake.mode = "wrong_shape"
    read_before = draft.read_at
    result = sync.run(sync.NIGHT)
    item.refresh_from_db()
    draft.refresh_from_db()
    assert (result.state, result.stopped_by) == ("stopped", Problem.UNREADABLE)
    assert item.status == Status.TERMINEE and draft.state == DraftState.DRAFT
    assert draft.read_at == read_before
    assert Connection.objects.get().last_problem == Problem.UNREADABLE


def test_an_unexpected_state_stays_unknown_and_never_blocks_the_night(linked, bexio_fake, bureau):
    """Un état qui n'est pas un petit entier : rien n'échoue, la ligne reste un brouillon."""
    item, draft = ready(bureau, bexio_fake, linked)
    bexio_fake.set_status(draft.bexio_id, "neuf")
    result = sync.run(sync.NIGHT)
    item.refresh_from_db()
    draft.refresh_from_db()
    assert result.state == "ok" and (result.read, result.invoiced) == (1, 0)
    assert draft.state == DraftState.DRAFT and draft.bexio_status is None
    assert item.status == Status.TERMINEE


def test_too_many_requests_pauses_and_stops(linked, bexio_fake, bureau):
    _item, draft = ready(bureau, bexio_fake, linked)
    bexio_fake.mode = "rate_limited"
    assert sync.run(sync.NIGHT).line() == "RESULT bexio paused"
    assert Connection.objects.get().paused_until > timezone.now()
    bexio_fake.mode = ""
    assert sync.run(sync.NIGHT).line() == "RESULT bexio paused"


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_the_pass_is_bounded_in_reads_and_time(linked, bexio_fake, bureau, monkeypatch):
    assert (sync.NIGHT.reads, sync.NIGHT.seconds) == (300, 600)
    assert (sync.BUTTON.reads, sync.BUTTON.seconds) == (30, 15)
    for _ in range(6):
        ready(bureau, bexio_fake, linked)
    assert sync.run(sync.Limits(reads=4, seconds=600)).read == 4
    clock = Clock()

    def slow(method, url, *, headers, body, timeout):
        if timeout < 4:
            clock.now += timeout
            raise TimeoutError
        clock.now += 4
        return bexio_fake(method, url, headers=headers, body=body, timeout=timeout)

    monkeypatch.setattr(client, "transport", slow)
    result = sync.run(sync.BUTTON, clock=clock)
    assert result.state == "ok" and result.read == 3
    assert clock.now - 1000 <= 15
    assert Connection.objects.get().last_sync_at is not None


def test_nothing_without_activation_or_account(settings, bexio_on, bexio_fake, direction):
    settings.BEXIO_ENABLED = False
    assert sync.run(sync.NIGHT).line() == "RESULT bexio off"
    settings.BEXIO_ENABLED = True
    assert sync.run(sync.NIGHT).line() == "RESULT bexio off"
    connect(bexio_fake, direction)
    Connection.objects.update(state="renew", access_token="", refresh_token="")
    assert sync.run(sync.NIGHT).line() == "RESULT bexio renew"
    assert not bexio_fake.seen("/2.0/kb_invoice/search", "POST")


def test_the_command_prints_one_result_line(linked, bexio_fake, bureau, capsys):
    _item, draft = ready(bureau, bexio_fake, linked)
    bexio_fake.set_status(draft.bexio_id, 9)
    call_command("bexio_sync")
    assert capsys.readouterr().out.strip().splitlines()[-1] == (
        "RESULT bexio read=1 invoiced=1 problems=0"
    )


def test_the_button_reads_bexio_now(linked, bexio_fake, bureau, login_client, technicien):
    item, draft = ready(bureau, bexio_fake, linked)
    bexio_fake.set_status(draft.bexio_id, 16)
    response = login_client(bureau).post(reverse("bexio:refresh"), follow=True)
    assert "1 facture passée « Facturée »" in response.content.decode()
    item.refresh_from_db()
    assert item.status == Status.FACTUREE
    assert login_client(technicien).post(reverse("bexio:refresh")).status_code == 403


@pytest.mark.parametrize(
    ("connected_ago", "synced_ago", "old"),
    [
        (timedelta(minutes=5), None, False),  # relié à l'instant : aucune nuit encore passée
        (timedelta(hours=23), None, False),
        (timedelta(days=2), None, True),  # relié depuis deux jours, jamais relu
        (timedelta(days=9), timedelta(hours=2), False),
        (timedelta(days=9), timedelta(days=2), True),
    ],
)
def test_the_stale_warning_counts_from_the_link_until_a_first_reading(
    linked, connected_ago, synced_ago, old
):
    """Juste après « Relier bexio », pas d'avertissement « plus d'un jour » (QA du kit)."""
    now = timezone.now()
    Connection.objects.update(
        connected_at=now - connected_ago,
        last_sync_at=None if synced_ago is None else now - synced_ago,
    )
    assert sync.last_sync_is_old(Connection.objects.get()) is old
