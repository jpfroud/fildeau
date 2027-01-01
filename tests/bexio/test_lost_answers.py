"""bexio : réponse perdue, facture illisible, facture annulée après coup (D-887 à D-889)."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.bexio import client as bexio_client
from apps.bexio import drafts, sync
from apps.bexio.models import Draft, DraftProblem, DraftState
from apps.interventions.models import Intervention, Status
from tests import factories
from tests.bexio.test_sync import linked, ready  # noqa: F401
from tests.bexio_fake import _json
from tests.timesheets.conftest import hours_entry

pytestmark = pytest.mark.django_db


def _hours(item, person, minutes):
    item.time_entries.all().delete()
    hours_entry(item, person, timezone.localdate() - timedelta(days=1), minutes=minutes)
    return Intervention.objects.get(pk=item.pk)


def _invoiced(bureau, fake, connection):
    item, draft = ready(bureau, fake, connection)
    fake.set_status(draft.bexio_id, 9)
    sync.run(sync.NIGHT)
    return item, draft


def _broken(fake, monkeypatch, *numbers):
    """bexio répond 500 pour ces factures seulement."""
    real = fake._api
    paths = {f"/2.0/kb_invoice/{number}" for number in numbers}

    def api(method, path, payload):
        return _json(500, {"error": "interne"}) if path in paths else real(method, path, payload)

    monkeypatch.setattr(fake, "_api", api)


def test_hours_corrected_after_a_lost_answer_are_flagged(  # noqa: PLR0913
    linked,  # noqa: F811
    bexio_fake,
    bureau,
    technicien,
    login_client,
):
    item, old = ready(bureau, bexio_fake, linked)
    old.delete()
    bexio_fake.invoices.clear()
    item = _hours(item, technicien, 120)
    bexio_fake.lose_next_create = True
    url = reverse("bexio:intervention_draft", args=[item.number])
    page = login_client(bureau).post(url, follow=True).content.decode()
    assert "a peut-être été créé" in page and "Rien n'a été créé" not in page.replace("&#x27;", "'")
    item = _hours(item, technicien, 180)
    draft = drafts.prepare(drafts.intervention_plan(item), connection=linked, actor=bureau)
    assert len(bexio_fake.invoices) == 1
    assert drafts.changes(draft, drafts.intervention_plan(item).sent) == [drafts.HOURS]


def test_one_unreadable_invoice_never_blocks_the_others(
    linked,  # noqa: F811
    bexio_fake,
    bureau,
    monkeypatch,
):
    _, bad = ready(bureau, bexio_fake, linked)
    item, good = ready(bureau, bexio_fake, linked)
    Draft.objects.filter(pk=bad.pk).update(read_at=timezone.now() - timedelta(days=3))
    bexio_fake.set_status(good.bexio_id, 9)
    _broken(bexio_fake, monkeypatch, bad.bexio_id)
    result = sync.run(sync.NIGHT)
    item.refresh_from_db()
    assert item.status == Status.FACTUREE
    assert (result.state, result.unread, result.invoiced) == ("ok", 1, 1)
    assert result.line() == "RESULT bexio read=1 invoiced=1 problems=1"
    bad.refresh_from_db()
    assert bad.state == DraftState.DRAFT and bad.problem == ""


def test_five_failures_in_a_row_stop_the_pass_but_not_the_next_one(
    linked,  # noqa: F811
    bexio_fake,
    bureau,
    monkeypatch,
):
    bad = [ready(bureau, bexio_fake, linked)[1] for _ in range(sync.MAX_FAILED)]
    item, good = ready(bureau, bexio_fake, linked)
    Draft.objects.exclude(pk=good.pk).update(read_at=timezone.now() - timedelta(days=3))
    bexio_fake.set_status(good.bexio_id, 9)
    _broken(bexio_fake, monkeypatch, *(draft.bexio_id for draft in bad))
    assert sync.run(sync.NIGHT).state == "stopped"
    assert sync.run(sync.NIGHT).invoiced == 1
    item.refresh_from_db()
    assert item.status == Status.FACTUREE


@pytest.mark.parametrize("what", ["cancelled", "deleted", "reverted"])
def test_an_invoice_undone_in_bexio_is_shown_until_seen(  # noqa: PLR0913
    linked,  # noqa: F811
    bexio_fake,
    bureau,
    login_client,
    what,
):
    item, draft = _invoiced(bureau, bexio_fake, linked)
    if what == "deleted":
        bexio_fake.delete_invoice(draft.bexio_id)
    else:
        bexio_fake.set_status(draft.bexio_id, 19 if what == "cancelled" else 7)
    sync.run(sync.NIGHT)
    draft.refresh_from_db()
    assert draft.problem == what
    office, page = login_client(bureau), reverse("billing:to_invoice")
    assert draft.get_problem_display() in office.get(page).content.decode()
    seen = reverse("bexio:intervention_seen", args=[item.number])
    assert office.post(seen, {"liste": "1"}).url == page
    sync.run(sync.NIGHT)
    assert draft.get_problem_display() not in office.get(page).content.decode()
    item.refresh_from_db()
    assert item.status == Status.FACTUREE


@pytest.mark.parametrize("seen", [False, True])
def test_a_reopened_intervention_is_prepared_again(linked, bexio_fake, bureau, login_client, seen):  # noqa: F811
    item, draft = _invoiced(bureau, bexio_fake, linked)
    bexio_fake.set_status(draft.bexio_id, 19)
    sync.run(sync.NIGHT)
    if seen:
        drafts.mark_seen(item, "i", actor=bureau)
    factories.force_status(item, Status.TERMINEE, invoice_ref="")
    item = Intervention.objects.get(pk=item.pk)
    page = login_client(bureau).get(reverse("billing:to_invoice")).content.decode()
    assert reverse("bexio:intervention_draft", args=[item.number]) in page
    assert drafts.open_draft(item, "i") is None
    again = drafts.prepare(drafts.intervention_plan(item), connection=linked, actor=bureau)
    assert again.attempt == 2
    draft.refresh_from_db()
    assert draft.state == DraftState.CANCELLED


def test_an_invoice_still_valid_keeps_its_place(linked, bexio_fake, bureau):  # noqa: F811
    item, _draft = _invoiced(bureau, bexio_fake, linked)
    factories.force_status(item, Status.TERMINEE, invoice_ref="")
    item = Intervention.objects.get(pk=item.pk)
    with pytest.raises(drafts.DraftRefused, match="Déjà préparée"):
        drafts.prepare(drafts.intervention_plan(item), connection=linked, actor=bureau)


def test_a_different_state_is_forgotten_once_reopened(linked, bexio_fake, bureau):  # noqa: F811
    item, draft = ready(bureau, bexio_fake, linked)
    factories.force_status(item, Status.ANNULEE)
    sync.run(sync.NIGHT)
    draft.refresh_from_db()
    assert draft.problem == DraftProblem.STATUS_DIFFERS
    factories.force_status(item, Status.TERMINEE)
    sync.run(sync.NIGHT)
    draft.refresh_from_db()
    assert draft.problem == "" and draft.state == DraftState.DRAFT


def test_a_creation_without_answer_is_unsure():
    with pytest.raises(bexio_client.BexioError) as lost, bexio_client.creating():
        raise bexio_client.BexioError(bexio_client.Problem.SLOW)
    with pytest.raises(bexio_client.BexioError) as refused, bexio_client.creating():
        raise bexio_client.BexioError(bexio_client.Problem.REFUSED)
    assert lost.value.unsure and not refused.value.unsure
