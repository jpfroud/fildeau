"""US7 : les acomptes rapprochés de bexio, en lecture seule (FR-042 ; D-383 ; R9)."""

from datetime import date, timedelta
from decimal import Decimal
from html import unescape

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.bexio import sync
from apps.bexio.client import BexioError
from apps.bexio.connection import set_article
from apps.bexio.models import Connection, DepositCheck, DepositOutcome, Problem
from apps.worksites import services
from apps.worksites.models import Deposit, Worksite
from tests.bexio.helpers import connect
from tests.worksites import make

pytestmark = pytest.mark.django_db
STEP_DAY = date(2026, 12, 14)  # dates fixes : l'essai ne dépend pas du jour où il tourne
DEPOSIT_DAY = date(2026, 12, 4)
FIELD_WORDS = (
    "bexio",
    "Montant différent",
    "en attente de paiement",
    "aucune facture de ce numéro",
)


@pytest.fixture
def linked(bexio_on, bexio_fake, direction):
    connection = connect(bexio_fake, direction)
    set_article(direction, connection, bexio_fake.articles[501])
    return Connection.objects.get()


@pytest.fixture
def site(bureau, technicien):
    found = make.worksite(bureau, team=[technicien])
    make.finish(make.step(found, bureau, start=STEP_DAY, team=[technicien]), bureau)
    return Worksite.objects.get(pk=found.pk)


def deposit(site, actor, reference, amount="3000.00", *, removed=False):
    now = timezone.now()
    return Deposit.objects.create(
        worksite=site,
        amount=Decimal(amount),
        date=DEPOSIT_DAY,
        reference=reference,
        created_by=actor,
        created_at=now,
        removed_at=now if removed else None,
        removed_by=actor if removed else None,
    )


@pytest.fixture
def deposits(site, bureau, bexio_fake):
    """Un acompte par réponse possible de bexio, plus un sans référence et un retiré."""
    paid = bexio_fake.add_invoice(document_nr="RE-00501", status=9, total="3000.00")
    bexio_fake.add_payment(paid["id"], "2026-12-10")
    bexio_fake.add_payment(paid["id"], "2026-12-12")
    partial = bexio_fake.add_invoice(document_nr="RE-00502", status=16, total="2500.00")
    bexio_fake.add_payment(partial["id"], "2026-12-11")
    bexio_fake.add_invoice(document_nr="RE-00503", status=8, total="1000.00")
    bexio_fake.add_invoice(document_nr="RE-00504", status=19, total="1000.00")
    bexio_fake.add_invoice(document_nr="RE-00506", status=8, total="500.00")
    bexio_fake.add_invoice(document_nr="RE-00506", status=8, total="500.00")
    return {
        "paid": deposit(site, bureau, "RE-00501"),
        "partial": deposit(site, bureau, "RE-00502", "2000.00"),
        "open": deposit(site, bureau, "RE-00503", "1000.00"),
        "cancelled": deposit(site, bureau, "RE-00504", "1000.00"),
        "missing": deposit(site, bureau, "AC-INCONNU", "800.00"),
        "several": deposit(site, bureau, "RE-00506", "500.00"),
        "plain": deposit(site, bureau, "", "700.00"),
        "removed": deposit(site, bureau, "RE-00501", removed=True),
    }


def checks() -> dict:
    return {check.deposit_id: check for check in DepositCheck.objects.all()}


def test_each_deposit_with_a_reference_gets_what_bexio_says(linked, bexio_fake, deposits):
    result = sync.run(sync.NIGHT)
    found = checks()
    assert set(found) == {
        deposits[key].pk for key in ("paid", "partial", "open", "cancelled", "missing", "several")
    }
    outcome = {
        key: found[deposits[key].pk].outcome for key in deposits if deposits[key].pk in found
    }
    assert outcome == {
        "paid": DepositOutcome.PAID,
        "partial": DepositOutcome.PARTIAL,
        "open": DepositOutcome.OPEN,
        "cancelled": DepositOutcome.CANCELLED,
        "missing": DepositOutcome.NOT_FOUND,
        "several": DepositOutcome.SEVERAL,
    }
    assert found[deposits["paid"].pk].paid_on == date(2026, 12, 12)
    assert found[deposits["partial"].pk].paid_on == date(2026, 12, 11)
    assert found[deposits["partial"].pk].amount_read == Decimal("2500.00")
    assert found[deposits["open"].pk].paid_on is None
    assert result.read == 8 and result.state == "ok"
    writes = [seen for seen in bexio_fake.requests if seen.method in ("PUT", "PATCH", "DELETE")]
    creates = [
        seen for seen in bexio_fake.requests if seen.path in ("/2.0/kb_invoice", "/2.0/contact")
    ]
    assert not writes and not creates


def test_the_finance_card_shows_the_last_reading_without_calling_bexio(
    linked, bexio_fake, login_client, bureau, site, deposits
):
    sync.run(sync.NIGHT)
    sent = len(bexio_fake.requests)
    url = reverse("worksites:detail", args=[site.number])
    page = unescape(login_client(bureau).get(url).content.decode())
    assert len(bexio_fake.requests) == sent
    assert "bexio : payée le 12.12.2026" in page
    assert "bexio : payée en partie, dernier paiement le 11.12.2026" in page
    assert page.count("Montant différent") == 1
    for text in (
        "bexio : en attente de paiement",
        "bexio : facture annulée",
        "bexio : aucune facture de ce numéro",
        "bexio : plusieurs factures de ce numéro",
    ):
        assert text in page


def test_the_field_never_sees_the_reconciliation(
    linked, bexio_fake, login_client, technicien, site, deposits
):
    sync.run(sync.NIGHT)
    field = login_client(technicien)
    for tab in ("", "etapes", "documents"):
        url = reverse("worksites:detail", args=[site.number])
        response = field.get(f"{url}?onglet={tab}" if tab else url)
        page = unescape(response.content.decode())
        for word in FIELD_WORDS:
            assert word not in page, (tab, word)


def test_cancelled_and_long_invoiced_worksites_are_not_read_again(
    linked, bexio_fake, bureau, technicien
):
    cancelled = make.worksite(bureau, name="Villa annulée")
    services.cancel(cancelled, actor=bureau)
    deposit(cancelled, bureau, "RE-09001")
    old = make.worksite(bureau, name="Villa facturée il y a longtemps")
    make.finish(make.step(old, bureau, start=STEP_DAY), bureau)
    services.set_invoice(old, "FA-ANCIENNE", actor=bureau)
    long_ago = timezone.now() - timedelta(days=61)
    Worksite.objects.filter(pk=old.pk).update(invoiced_at=long_ago)
    deposit(old, bureau, "RE-09002")
    recent = make.worksite(bureau, name="Villa facturée hier")
    make.finish(make.step(recent, bureau, start=STEP_DAY), bureau)
    services.set_invoice(recent, "FA-RECENTE", actor=bureau)
    kept = deposit(recent, bureau, "RE-09003")
    sync.run(sync.NIGHT)
    assert set(checks()) == {kept.pk}


def test_deposits_share_the_read_budget_after_the_drafts(linked, bexio_fake, site, deposits):
    """Deux lectures gardées par acompte (recherche, puis paiements) : 3 lectures n'en
    permettent qu'un par passe ; la passe suivante reprend par ceux jamais lus."""
    first = sync.run(sync.Limits(reads=3, seconds=15))
    assert first.read <= 3 and list(checks()) == [deposits["paid"].pk]
    second = sync.run(sync.Limits(reads=3, seconds=15))
    assert second.read <= 3 and set(checks()) == {deposits["paid"].pk, deposits["partial"].pk}


class StubApi:
    """Réponses choisies de bexio, pour les cas rares qu'un vrai serveur donne mal à reproduire."""

    def __init__(self, search, payments=()):
        self.connection = Connection(company_id=4242)
        self.search, self.payments = search, payments

    def post(self, path, body, *, expect=None):
        return self._shaped(self.search, expect)

    def get(self, path, *, expect=None):
        if isinstance(self.payments, Exception):
            raise self.payments
        return self._shaped(list(self.payments), expect)

    @staticmethod
    def _shaped(answer, expect):
        """Comme ``Api.call`` : une réponse d'une autre forme que celle attendue est illisible."""
        if expect is not None and not isinstance(answer, expect):
            raise BexioError(Problem.UNREADABLE)
        return answer


def test_an_unreadable_answer_stops_the_pass_without_noting_anything(site, bureau):
    kept = deposit(site, bureau, "RE-00501")
    with pytest.raises(BexioError) as raised:
        sync._check_deposit(StubApi({"error": "oups"}), kept.pk, sync.Result())
    assert raised.value.kind == Problem.UNREADABLE
    assert not DepositCheck.objects.exists()


def test_an_invoice_deleted_between_both_reads_is_not_found(site, bureau):
    kept = deposit(site, bureau, "RE-00501")
    found = [{"id": 501, "kb_item_status_id": 9, "total": "3000.00"}]
    sync._check_deposit(StubApi(found, BexioError(Problem.NOT_FOUND)), kept.pk, sync.Result())
    check = DepositCheck.objects.get()
    assert (check.outcome, check.bexio_id, check.amount_read) == (
        DepositOutcome.NOT_FOUND,
        None,
        None,
    )


def test_odd_values_from_bexio_are_kept_out(site, bureau):
    kept = deposit(site, bureau, "RE-00501")
    found = [{"id": "x"}, {"id": 501, "kb_item_status_id": "?", "total": "1e30"}]
    payments = [{"date": "pas une date"}, {"date": None}]
    sync._check_deposit(StubApi(found, payments), kept.pk, sync.Result())
    check = DepositCheck.objects.get()
    assert (check.outcome, check.bexio_id, check.amount_read) == (DepositOutcome.OPEN, 501, None)
