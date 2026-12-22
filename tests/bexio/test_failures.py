"""US8 : une panne de bexio n'arrête rien d'autre et se signale (FR-050 à FR-054 ; R6)."""

import logging
from datetime import date
from html import unescape

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.bexio import client, sync
from apps.bexio.connection import set_article
from apps.bexio.models import Connection, ContactLink, Draft, DraftState
from apps.core.models import AuditEntry
from apps.interventions.models import Intervention, Status, TimeEntry
from tests import factories
from tests.bexio.helpers import connect
from tests.bexio_fake import Reply

pytestmark = pytest.mark.django_db
EXPECTED = {
    "down": "bexio ne répond pas pour l'instant.",
    "slow": "bexio répond trop lentement.",
    "maintenance": "bexio est en maintenance.",
    "garbage": "La réponse de bexio est illisible.",
    "huge": "La réponse de bexio est illisible.",
    "wrong_shape": "La réponse de bexio est illisible.",
}
CANARY = "CANARI-TEXTE-BRUT-DE-BEXIO"


@pytest.fixture
def linked(bexio_on, bexio_fake, direction):
    connection = connect(bexio_fake, direction)
    set_article(direction, connection, bexio_fake.articles[501])
    return Connection.objects.get()


@pytest.fixture
def item(linked, bexio_fake, bureau):
    """Intervention terminée dont le destinataire est relié à un contact bexio."""
    made = factories.intervention(bureau)
    factories.force_status(made, Status.TERMINEE)
    made = Intervention.objects.get(pk=made.pk)
    contact = next(iter(bexio_fake.contacts.values()))
    ContactLink.objects.create(
        requester=made.bill_to,
        company_id=linked.company_id,
        contact_id=contact["id"],
        contact_nr=contact["nr"],
        linked_by=bureau,
        linked_at=timezone.now(),
    )
    return made


def text(response) -> str:
    return unescape(response.content.decode())


@pytest.mark.parametrize("mode", sorted(EXPECTED))
def test_every_gesture_says_it_clearly_and_changes_nothing(
    mode, item, bexio_fake, login_client, bureau, direction
):
    bexio_fake.mode = mode
    office, boss = login_client(bureau), login_client(direction)
    search = office.get(reverse("bexio:contact_search", args=[item.bill_to.pk]), {"q": "Exemple"})
    assert EXPECTED[mode] in text(search)
    prepared = office.post(reverse("bexio:intervention_draft", args=[item.number]), follow=True)
    assert "Rien n'a été créé dans bexio." in text(prepared) and EXPECTED[mode] in text(prepared)
    assert not Draft.objects.filter(state=DraftState.DRAFT).exists()
    assert not bexio_fake.invoices
    articles = boss.get(reverse("bexio:articles"), {"q": "Main"})
    assert EXPECTED[mode] in text(articles)
    refreshed = office.post(reverse("bexio:refresh"), follow=True)
    assert "Relecture interrompue." in text(refreshed)
    connection = Connection.objects.get()
    assert connection.state == "connected" and connection.last_problem


def test_too_many_requests_waits_and_says_until_when(item, bexio_fake, login_client, bureau):
    office = login_client(bureau)
    bexio_fake.mode, bexio_fake.retry_after = "rate_limited", "300"
    url = reverse("bexio:contact_search", args=[item.bill_to.pk])
    page = text(office.get(url, {"q": "Exemple"}))
    until = timezone.localtime(Connection.objects.get().paused_until)
    assert f"Réessayez après {until:%H:%M}." in page
    sent = len(bexio_fake.requests)
    bexio_fake.mode = ""
    assert "Réessayez après" in text(office.get(url, {"q": "Exemple"}))
    office.post(reverse("bexio:intervention_draft", args=[item.number]))
    assert sync.run(sync.NIGHT).line() == "RESULT bexio paused"
    assert len(bexio_fake.requests) == sent


def test_refused_access_asks_the_direction_to_reconnect(
    item, bexio_fake, login_client, bureau, direction
):
    office = login_client(bureau)
    bexio_fake.mode = "unauthorized"
    page = text(office.get(reverse("bexio:contact_search", args=[item.bill_to.pk])))
    assert "bexio est à reconnecter par la Direction" in page
    connection = Connection.objects.get()
    assert connection.state == "renew" and not connection.access_token
    assert AuditEntry.objects.filter(action="bexio.renew").exists()
    assert "Connexion à renouveler" in text(login_client(direction).get(reverse("bexio:settings")))
    assert "bexio est à reconnecter par la Direction" in text(
        office.get(reverse("billing:to_invoice"))
    )


class Clock:
    def __init__(self):
        self.now = 500.0

    def __call__(self):
        return self.now


def test_a_gesture_ends_within_15_seconds(
    item, bexio_fake, login_client, bureau, technicien, monkeypatch
):
    """Chaque appel prend 6 s : la troisième demande n'a plus que 3 s, et le geste s'arrête."""
    TimeEntry.objects.create(
        intervention=item,
        worker=technicien,
        entered_by=technicien,
        day=date(2026, 12, 14),
        duration_minutes=60,
    )
    assert (client.GESTURE_SECONDS, client.CALL_SECONDS) == (15, 10)
    clock = Clock()
    timeouts = []

    def slow(method, url, *, headers, body, timeout):
        timeouts.append(timeout)
        if timeout < 6:
            clock.now += timeout
            raise TimeoutError
        clock.now += 6
        return bexio_fake(method, url, headers=headers, body=body, timeout=timeout)

    monkeypatch.setattr(client.Deadline.__init__, "__defaults__", (15, clock))
    monkeypatch.setattr(client, "transport", slow)
    response = login_client(bureau).post(
        reverse("bexio:intervention_draft", args=[item.number]), follow=True
    )
    assert "bexio répond trop lentement." in text(response)
    assert timeouts == [10, 9, 3] and clock.now - 500 == 15
    assert not bexio_fake.invoices


def test_pages_without_bexio_never_wait_for_it(item, bexio_fake, login_client, bureau):
    bexio_fake.mode = "slow"
    sent = len(bexio_fake.requests)
    office = login_client(bureau)
    for url in (
        reverse("planning:week"),
        reverse("interventions:detail", args=[item.number]),
        reverse("billing:to_invoice"),
        reverse("directory:requester", args=[item.bill_to.pk]),
    ):
        assert office.get(url).status_code == 200, url
    assert len(bexio_fake.requests) == sent


def test_no_secret_nor_raw_bexio_text_leaks(
    item, bexio_fake, login_client, bureau, monkeypatch, caplog
):
    caplog.set_level(logging.DEBUG)

    def refusing(method, url, *, headers, body, timeout):
        if method == "POST" and url.endswith("/2.0/kb_invoice"):
            body = f'{{"error": "{CANARY}", "detail": "{CANARY}"}}'.encode()
            return Reply(422, {"content-type": "application/json"}, body)
        return bexio_fake(method, url, headers=headers, body=body, timeout=timeout)

    monkeypatch.setattr(client, "transport", refusing)
    response = login_client(bureau).post(
        reverse("bexio:intervention_draft", args=[item.number]), follow=True
    )
    page = text(response)
    assert "bexio a refusé la demande." in page
    secrets = [CANARY, *bexio_fake.access, *bexio_fake.refresh, "secret-factice"]
    journal = " ".join(
        f"{entry.old_value} {entry.new_value} {entry.field}" for entry in AuditEntry.objects.all()
    )
    drafts = " ".join(str(draft.__dict__) for draft in Draft.objects.all())
    for secret in secrets:
        assert secret not in page and secret not in journal
        assert secret not in caplog.text and secret not in drafts
