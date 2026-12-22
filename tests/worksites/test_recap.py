"""Récapitulatif de fin de chantier (spec 020, US3 ; FR-008, D-331 ; tâches T018 et T019).
Chantiers, travaux et acomptes fictifs."""

import re
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.html import escape

from apps.core.middleware import CONTENT_SECURITY_POLICY
from apps.worksites import extras, files, finance, services
from apps.worksites.models import Deposit, ExtraWork, ExtraWorkState
from tests import files as test_files
from tests import pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

BILLABLE, NOT_BILLABLE = ExtraWorkState.BILLABLE, ExtraWorkState.NOT_BILLABLE


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(
        bureau, name="Villa du Récapitulatif", team=[technicien], quote_amount=Decimal("12000")
    )


@pytest.fixture
def step(site, bureau, technicien):
    return make.step(site, bureau, label="Colonnes", team=[technicien])


def _recap_url(site):
    return reverse("worksites:recap", args=[site.number])


def _deposit(site, actor, amount, day, reference=""):
    return Deposit.objects.create(
        worksite=site, amount=Decimal(amount), date=day, reference=reference, created_by=actor
    )


def _work(site, actor, text, state=None, *, by=None, step=None, reduced=()):
    work = extras.add(site, actor=actor, text=text, step=step, reduced=reduced)
    if state is not None:
        extras.classify(work, state, actor=by)
    return work


def test_the_recap_groups_works_oldest_first_and_counts_deposits(site, step, bureau, technicien):
    reduced = files.reduce_all([test_files.image(name="vanne.png")])
    first = _work(
        site, technicien, "Vanne fictive", BILLABLE, by=bureau, step=step, reduced=reduced
    )
    ExtraWork.objects.filter(pk=first.pk).update(created_at=first.created_at - timedelta(days=2))
    _work(site, technicien, "Raccord fictif", BILLABLE, by=bureau)
    _work(site, technicien, "Nettoyage fictif", NOT_BILLABLE, by=bureau)
    _work(site, technicien, "Siphon fictif")
    gone = _work(site, technicien, "Retiré fictif", BILLABLE, by=bureau)
    extras.remove(gone, actor=bureau)
    _deposit(site, bureau, "2500.00", make.today(), "AC-2")
    _deposit(site, bureau, "3000.00", make.today() - timedelta(days=5), "AC-1")
    removed = _deposit(site, bureau, "999.00", make.today())
    Deposit.objects.filter(pk=removed.pk).update(removed_at=removed.created_at, removed_by=bureau)
    found = finance.recap(site)
    assert [work.text for work in found.billable] == ["Vanne fictive", "Raccord fictif"]
    assert [work.text for work in found.not_billable] == ["Nettoyage fictif"]
    assert [work.text for work in found.to_classify] == ["Siphon fictif"]
    assert [photo.name for photo in found.billable[0].photos] == ["vanne.jpg"]
    assert found.billable[0].step_label == "Colonnes"
    assert [line.reference for line in found.deposits] == ["AC-1", "AC-2"]
    assert (found.balance.deposits, found.balance.remaining) == (
        Decimal("5500.00"),
        Decimal("6500.00"),
    )


def test_a_finished_site_serves_its_recap_to_the_office(office, site, step, bureau, technicien):
    _work(site, technicien, "Vanne fictive", BILLABLE, by=bureau)
    _work(site, technicien, "Siphon fictif")
    _deposit(site, bureau, "3000.00", make.today(), "AC-1")
    make.finish(step, bureau)
    page = office.get(_recap_url(site)).content.decode()
    assert "Récapitulatif du chantier" in page and "Villa du Récapitulatif" in page
    assert "Travaux supplémentaires à facturer (1)" in page and "Vanne fictive" in page
    assert "Encore à décider (1)" in page and "Siphon fictif" in page
    assert "Non facturables" not in page  # pas de carte vide (R-50)
    assert "CHF 3&#x27;000.00" in page and "réf. AC-1" in page
    assert "<dt>Reste à facturer</dt>" in page and "CHF 9&#x27;000.00" in page
    assert make.CLIENT in page
    billable = page[page.index("fin-recap-billable") : page.index("fin-recap-to-classify")]
    assert "Siphon fictif" not in billable


def test_a_work_noted_after_the_invoice_is_flagged(office, site, step, bureau, technicien):
    make.finish(step, bureau)
    services.set_invoice(site, "FA-ESSAI-4", actor=bureau)
    _work(site, technicien, "Fuite fictive après la facture")
    page = office.get(_recap_url(site)).content.decode()
    to_classify = page[page.index("fin-recap-to-classify") :]
    assert "Fuite fictive après la facture" in to_classify
    assert "Noté après la facture" in to_classify
    assert 'Facture <span class="doc-ref">FA-ESSAI-4</span>' in page


def test_the_excess_and_a_missing_quote_are_written(office, bureau):
    for quote, expected in (
        (Decimal("1000"), "Acomptes au-delà du devis de CHF 500.00"),
        (None, "Saisissez le montant du devis pour le calculer."),
    ):
        site = make.worksite(bureau, name=f"Villa {quote}", quote_amount=quote)
        make.finish(make.step(site, bureau), bureau)
        _deposit(site, bureau, "1500.00", make.today())
        page = office.get(_recap_url(site)).content.decode()
        assert escape(expected) in page, quote


def test_before_the_end_the_recap_sends_back_to_the_sheet(office, site, step, bureau):
    for prepare in (lambda: None, lambda: services.cancel(site, actor=bureau)):
        prepare()
        response = office.get(_recap_url(site), follow=True)
        assert response.redirect_chain[-1][0] == reverse("worksites:detail", args=[site.number])
        assert escape(finance.RECAP_LATER) in response.content.decode()
    empty = make.worksite(bureau, name="Sans étape")
    response = office.get(_recap_url(empty), follow=True)
    assert escape(finance.RECAP_LATER) in response.content.decode()


def test_the_technician_gets_403_and_the_recap_never_shows_profitability(
    login_client, field, site, step, bureau, direction
):
    make.finish(step, bureau)
    assert field.get(_recap_url(site)).status_code == 403
    missing = reverse("worksites:recap", args=["CH-2026-999"])
    assert field.get(missing).status_code == 403  # la politique passe avant l'objet
    page = login_client(direction).get(_recap_url(site)).content.decode()
    pages.assert_absent(page, ("Rentabilité", "Coût horaire", "Main-d'œuvre", "Perte"))


def test_the_print_button_needs_no_inline_script(office, site, step, bureau):
    make.finish(step, bureau)
    response = office.get(_recap_url(site))
    page = response.content.decode()
    assert '<button type="button" class="secondary fin-print" data-print>Imprimer</button>' in page
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", page)
    assert response["Content-Security-Policy"] == CONTENT_SECURITY_POLICY  # en-tête inchangée


def test_the_recap_reads_a_fixed_number_of_queries(office, site, step, bureau, technicien):
    """50 travaux et 20 acomptes : le même nombre de requêtes qu'avec un seul de chaque."""

    def count():
        with CaptureQueriesContext(connection) as queries:
            assert office.get(_recap_url(site)).status_code == 200
        return len(queries)

    make.finish(step, bureau)
    _work(site, technicien, "Travail fictif 0", BILLABLE, by=bureau)
    _deposit(site, bureau, "10.00", make.today())
    small = count()
    for rank in range(1, 50):
        _work(site, technicien, f"Travail fictif {rank}", BILLABLE if rank % 2 else None, by=bureau)
    for rank in range(1, 20):
        _deposit(site, bureau, "10.00", date(2026, 1, 1) + timedelta(days=rank))
    assert count() == small


def test_print_sits_beside_the_name_and_the_extra_work_is_recalled(
    office, site, step, bureau, technicien
):
    """Lot L5 (C-G14) : « Imprimer » dans la première carte, à droite du nom ; sous le reste à
    facturer, le travail en plus du devis, rappelé avec son mot et son icône."""
    _work(site, technicien, "Vanne fictive", BILLABLE, by=bureau)
    make.finish(step, bureau)
    page = office.get(_recap_url(site)).content.decode()
    head = page[page.index('class="fin-recap-site-head"') : page.index('<dl class="ws-facts">')]
    assert 'id="fin-recap-site"' in head and "data-print>Imprimer</button>" in head
    line = "En plus du devis : 1 travail supplémentaire à facturer, listé plus haut."
    assert f'<p class="fin-recap-extra i-alert">{line}</p>' in page
    assert page.index("<dt>Reste à facturer</dt>") < page.index(line)
    _work(site, technicien, "Robinet fictif", BILLABLE, by=bureau)
    page = office.get(_recap_url(site)).content.decode()
    assert "En plus du devis : 2 travaux supplémentaires à facturer, listés plus haut." in page


def test_without_extra_work_to_invoice_nothing_is_recalled(office, site, step, bureau):
    make.finish(step, bureau)
    assert "fin-recap-extra" not in office.get(_recap_url(site)).content.decode()


def test_the_invoice_reference_ends_the_recap(office, site, step, bureau):
    """C-G14, point 5 de f4 dans « décidé contre fait » : la page ne disait pas quoi faire
    ensuite. Le champ « Référence de la facture » la termine, comme sur la fiche (FR-061) ;
    l'enregistrer sort le chantier de « À facturer ». Il ne s'imprime pas."""
    make.finish(step, bureau)
    page = office.get(_recap_url(site)).content.decode()
    assert page.index("Récapitulatif établi le") < page.index('id="ws-invoice-title"')
    card = page[page.index('id="ws-invoice-title"') :]
    assert f'action="{reverse("worksites:invoice", args=[site.number])}"' in card
    assert 'name="invoice_reference"' in card and ">Enregistrer<" in card
    assert 'class="card ws-invoice-card fin-recap-invoice"' in page
    url = reverse("worksites:invoice", args=[site.number])
    office.post(url, {"invoice_reference": "FA-2026-0042"})
    page = office.get(_recap_url(site)).content.decode()
    assert 'value="FA-2026-0042"' in page and "Facturé le " in page


def test_works_and_photos_are_signed_author_then_date(office, site, step, bureau, technicien):
    """C-F15, point 22 de f4 dans « décidé contre fait » : un travail signé « date · auteur »
    au récapitulatif, « auteur · date » sur la fiche, et une photo « étape · auteur, date » ;
    un seul ordre partout : l'auteur, la date, puis l'étape."""
    _work(site, technicien, "Vanne fictive", step=step)
    make.photo(site, technicien, step_=step)
    make.finish(step, bureau)
    signed = re.compile(
        r'<p class="hint">Tom Terrain · \d\d\.\d\d\.\d{4}[^<]*? · étape « Colonnes »'
    )
    sheet = reverse("worksites:detail", args=[site.number])
    pages_ = {
        "récapitulatif": office.get(_recap_url(site)),
        "fiche": office.get(sheet),
        "photos": office.get(sheet, {"onglet": "photos"}),
    }
    for where, response in pages_.items():
        assert signed.search(pages.as_read(response.content.decode())), where
