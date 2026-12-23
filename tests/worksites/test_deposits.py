"""Acomptes (spec 020, US4 ; FR-012, FR-013, D-332 ; tâche T021). Montants fictifs.

Ajout et retrait sous le verrou du chantier, puis son état lu : refusés sur un chantier annulé
ou facturé ; un acompte retiré sort des totaux et reste au journal ; saisie suisse lue sur le
serveur, formes du quickstart refusées."""

import threading
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.urls import reverse
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.worksites import finance, services
from apps.worksites.forms import DepositForm
from apps.worksites.models import Deposit, Worksite
from tests import pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

PAST = timedelta(days=14)


@pytest.fixture
def site(bureau):
    return make.worksite(bureau, name="Villa des Acomptes", quote_amount=Decimal("12000"))


def _add_url(site) -> str:
    return reverse("worksites:deposit_add", args=[site.number])


def _remove_url(site, deposit) -> str:
    return reverse("worksites:deposit_remove", args=[site.number, deposit.pk])


def _journal(site, deposit) -> list[tuple[str, str, str]]:
    entries = AuditEntry.objects.filter(
        object_type="worksite", object_id=str(site.pk), field=f"deposit:{deposit.pk}"
    ).order_by("at", "id")
    return [(entry.action, entry.old_value, entry.new_value) for entry in entries]


def _invoice(site, bureau):
    make.finish(make.step(site, bureau), bureau)
    services.set_invoice(site, "FA-ESSAI-21", actor=bureau)


def test_deposits_add_up_and_a_removed_one_leaves_the_totals(site, bureau):
    day = make.today() - PAST
    first = finance.add_deposit(
        site, actor=bureau, amount=Decimal("3000.00"), day=day, reference="AC-1"
    )
    finance.add_deposit(site, actor=bureau, amount=Decimal("2500.00"), day=make.today())
    found = finance.balance(
        site.quote_amount, (line.amount for line in finance.deposit_lines(site))
    )
    assert (found.deposits, found.remaining) == (Decimal("5500.00"), Decimal("6500.00"))
    assert finance.remove_deposit(first, actor=bureau) is True
    assert [line.amount for line in finance.deposit_lines(site)] == [Decimal("2500.00")]
    assert finance.remove_deposit(first, actor=bureau) is False  # rien ne change
    text = f"CHF 3'000.00 du {day:%d.%m.%Y}, réf. AC-1"
    assert _journal(site, first) == [
        ("worksite.deposit_add", "", text),
        ("worksite.deposit_remove", text, ""),
    ]
    assert Deposit.objects.filter(pk=first.pk, removed_by=bureau).exists()  # rien d'effacé


def test_deposit_lines_follow_their_date_then_their_entry(site, bureau):
    later = finance.add_deposit(site, actor=bureau, amount=Decimal("1.00"), day=make.today())
    early = finance.add_deposit(site, actor=bureau, amount=Decimal("2.00"), day=make.today() - PAST)
    same_day = finance.add_deposit(site, actor=bureau, amount=Decimal("3.00"), day=make.today())
    lines = finance.deposit_lines(site, removable=True)
    assert [line.pk for line in lines] == [early.pk, later.pk, same_day.pk]
    assert lines[0].remove_url == _remove_url(site, early)
    assert all(line.remove_url == "" for line in finance.deposit_lines(site))


def test_the_office_adds_a_deposit_written_the_swiss_way(office, site):
    day = make.today() - PAST
    page = office.get(_add_url(site)).content.decode()
    assert f'value="{make.today():%Y-%m-%d}"' in page  # aujourd'hui proposé
    assert 'inputmode="decimal"' in page
    response = office.post(
        _add_url(site), {"amount": "3'000.50", "day": f"{day:%Y-%m-%d}", "reference": "  AC-1 "}
    )
    assert response.status_code == 302
    assert response["Location"] == reverse("worksites:detail", args=[site.number]) + (
        "#suivi-financier"
    )
    deposit = Deposit.objects.get(worksite=site)
    assert (deposit.amount, deposit.date, deposit.reference) == (Decimal("3000.50"), day, "AC-1")
    page = office.get(response["Location"]).content.decode()
    assert escape("Acompte de CHF 3'000.50 enregistré.") in page


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("0", "Le montant doit être plus grand que zéro."),
        ("-5", "Le montant ne peut pas être négatif."),
        ("12.345", "Deux décimales au plus : les centimes."),
        ("1.000,50", "sans mêler les deux"),
        ("", "Indiquez le montant."),
        ("12'500.50.1", "Écrivez un montant en francs"),
    ],
)
def test_the_quickstart_amounts_are_refused(office, site, text, message):
    response = office.post(_add_url(site), {"amount": text, "day": f"{make.today():%Y-%m-%d}"})
    assert response.status_code == 200
    assert escape(message) in response.content.decode()
    assert not Deposit.objects.exists()


@pytest.mark.parametrize(
    ("day", "message"),
    [
        (lambda today: today + timedelta(days=1), "ne peut pas être après aujourd'hui"),
        (lambda today: date(1999, 12, 31), "ne peut pas être avant le 01.01.2000"),
        (lambda today: None, "Indiquez la date de l'acompte."),
    ],
)
def test_a_future_or_too_old_date_is_refused(day, message):
    today = make.today()
    chosen = day(today)
    form = DepositForm({"amount": "10", "day": f"{chosen:%Y-%m-%d}" if chosen else ""}, today=today)
    assert not form.is_valid()
    assert any(message in error for error in form.errors["day"])
    assert DepositForm(
        {"amount": "10", "day": "2000-01-01", "reference": "x" * 51}, today=today
    ).errors.keys() == {"reference"}


def test_a_cancelled_or_invoiced_site_refuses_deposits(office, site, bureau):
    deposit = finance.add_deposit(site, actor=bureau, amount=Decimal("10.00"), day=make.today())
    _invoice(site, bureau)
    data = {"amount": "10", "day": f"{make.today():%Y-%m-%d}"}
    for url, sent in ((_add_url(site), data), (_remove_url(site, deposit), {})):
        page = office.post(url, sent, follow=True).content.decode()
        assert escape(finance.DEPOSIT_INVOICED) in page, url
    page = office.get(_add_url(site), follow=True).content.decode()
    assert escape(finance.DEPOSIT_INVOICED) in page
    with pytest.raises(ValidationError, match="Ce chantier est facturé"):
        finance.add_deposit(site, actor=bureau, amount=Decimal("1.00"), day=make.today())
    services.set_invoice(site, "", actor=bureau)  # effacer la référence rouvre tout
    services.cancel(site, actor=bureau)
    page = office.post(_remove_url(site, deposit), follow=True).content.decode()
    assert escape(finance.DEPOSIT_CANCELLED) in page
    with pytest.raises(ValidationError, match="Ce chantier est annulé"):
        finance.add_deposit(site, actor=bureau, amount=Decimal("1.00"), day=make.today())
    assert list(Deposit.objects.values_list("pk", "removed_at")) == [(deposit.pk, None)]


def test_a_removed_deposit_answers_once_then_says_so(office, site, bureau):
    deposit = finance.add_deposit(site, actor=bureau, amount=Decimal("10.00"), day=make.today())
    first = office.post(_remove_url(site, deposit), follow=True).content.decode()
    assert escape("Acompte de CHF 10.00 retiré.") in first
    again = office.post(_remove_url(site, deposit), follow=True).content.decode()
    assert escape(finance.DEPOSIT_GONE) in again
    assert [action for action, _, _ in _journal(site, deposit)] == [
        "worksite.deposit_add",
        "worksite.deposit_remove",
    ]


def test_the_technician_gets_403_and_another_site_404(login_client, field, office, site, bureau):
    deposit = finance.add_deposit(site, actor=bureau, amount=Decimal("10.00"), day=make.today())
    missing = reverse("worksites:deposit_add", args=["CH-2026-999"])
    for url in (_add_url(site), _remove_url(site, deposit), missing):
        assert field.get(url).status_code == 403, url  # la politique passe avant l'objet
        assert field.post(url, {"amount": "10"}).status_code == 403, url
    other = make.worksite(bureau, name="Villa Voisine")
    stray = reverse("worksites:deposit_remove", args=[other.number, deposit.pk])
    assert office.post(stray).status_code == 404
    assert office.get(missing).status_code == 404
    assert list(Deposit.objects.values_list("removed_at", flat=True)) == [None]


def _posed(bureau):
    with transaction.atomic():
        site = make.worksite(bureau, name="Villa Concurrente", quote_amount=Decimal("100"))
        step = make.step(site, bureau)
        make.finish(step, bureau)
        deposit = finance.add_deposit(site, actor=bureau, amount=Decimal("10.00"), day=make.today())
    return site, deposit


def _together(*gestures):
    """Chaque geste dans sa connexion et sa transaction, lancés ensemble."""
    barrier = threading.Barrier(len(gestures))
    results: list = [None] * len(gestures)

    def run(rank, gesture):
        try:
            barrier.wait()
            with transaction.atomic():
                results[rank] = gesture()
        except Exception as error:  # noqa: BLE001 - le résultat est relu par le test
            results[rank] = error
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=pair) for pair in enumerate(gestures)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


@pytest.mark.django_db(transaction=True)
def test_two_removals_at_once_write_one_line(bureau):
    site, deposit = _posed(bureau)
    results = _together(
        lambda: finance.remove_deposit(Deposit.objects.get(pk=deposit.pk), actor=bureau),
        lambda: finance.remove_deposit(Deposit.objects.get(pk=deposit.pk), actor=bureau),
    )
    assert sorted(results) == [False, True]
    assert [action for action, _, _ in _journal(site, deposit)].count(
        "worksite.deposit_remove"
    ) == 1


@pytest.mark.django_db(transaction=True)
def test_a_deposit_during_the_invoice_never_lands_on_an_invoiced_site(bureau):
    """Acompte pendant la saisie de la référence de facture (R8) : l'un attend l'autre ;
    l'acompte passe avant la facture, ou il est refusé, jamais après."""
    site, _ = _posed(bureau)
    results = _together(
        lambda: services.set_invoice(Worksite.objects.get(pk=site.pk), "FA-12", actor=bureau),
        lambda: finance.add_deposit(
            Worksite.objects.get(pk=site.pk), actor=bureau, amount=Decimal("5.00"), day=make.today()
        ),
    )
    assert results[0] is True
    added = Deposit.objects.filter(worksite=site, amount=Decimal("5.00")).first()
    if added is None:
        assert isinstance(results[1], ValidationError)
    else:
        invoiced = AuditEntry.objects.get(action="worksite.invoice", object_id=str(site.pk))
        added_entry = AuditEntry.objects.get(field=f"deposit:{added.pk}")
        assert (added_entry.at, added_entry.pk) < (invoiced.at, invoiced.pk)


def test_the_form_shows_the_quote_what_is_paid_and_what_is_left(office, site, bureau):
    """Lot L5 (C-G17) : au-dessus du montant, sans revenir à la fiche ; au-delà du devis
    (permis, D-332), l'excédent à la place du reste ; sans devis, « Devis à saisir »."""
    day = date(2026, 12, 1)
    finance.add_deposit(site, actor=bureau, amount=Decimal("3000"), day=day, reference="")
    page = pages.as_read(office.get(_add_url(site)).content.decode())

    # Montants « CHF 12'000.00 » (lot L1, D-391), l'apostrophe échappée dans la page.
    # Point 8 de f4 dans « décidé contre fait » (décision 14) : dans l'encadré d'aide, une ligne
    # chacun, au-dessus du formulaire au téléphone et à sa droite dès 1024 px (form-with-aid) ;
    # les montants à droite, comme sur la fiche (R37-4).
    def rows(*lines) -> str:
        return "".join(f"<div><dt>{name}</dt><dd>{text}</dd></div>" for name, text in lines)

    context = rows(
        ("Devis", "CHF 12&#x27;000.00"),
        ("Déjà versé", "CHF 3&#x27;000.00"),
        ("Reste", "CHF 9&#x27;000.00"),
    )
    aid = '<aside class="form-aid" aria-label="Devis et acomptes">'
    assert f'{aid}<dl class="fin-balance" id="acompte-contexte">{context}</dl>' in page
    form = page.index('<form method="post" class="stack ws-form"')
    assert page.index('<div class="form-with-aid">') < page.index(aid) < form
    finance.add_deposit(site, actor=bureau, amount=Decimal("9500"), day=day, reference="")
    page = pages.as_read(office.get(_add_url(site)).content.decode())
    over = rows(("Déjà versé", "CHF 12&#x27;500.00"), ("De plus que le devis", "CHF 500.00"))
    assert f"{over}</dl>" in page
    bare = make.worksite(bureau, name="Villa Sans Devis", quote_amount=None)
    page = pages.as_read(office.get(_add_url(bare)).content.decode())
    assert f"{rows(('Devis', 'À saisir'), ('Déjà versé', 'CHF 0.00'))}</dl>" in page


def test_the_technician_never_reads_the_balance_of_the_form(field, site, bureau):
    """Lot L5 (C-G17) : refusé avant toute donnée ; ni devis, ni versé, ni reste."""
    finance.add_deposit(
        site, actor=bureau, amount=Decimal("3000"), day=date(2026, 12, 1), reference=""
    )
    response = field.get(_add_url(site))
    assert response.status_code == 403
    page = response.content.decode()
    for text in ("CHF", "Devis", "déjà versé", "reste", "12\xa0000"):
        assert text not in page, text
