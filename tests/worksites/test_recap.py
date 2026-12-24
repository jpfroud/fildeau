"""Récapitulatif de fin de chantier (spec 020, US3 ; FR-008, D-331 ; tâches T018 et T019).
Chantiers, travaux et acomptes fictifs."""

import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from html import unescape

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.middleware import CONTENT_SECURITY_POLICY
from apps.worksites import extras, files, finance, services
from apps.worksites import hours as site_hours
from apps.worksites.models import Deposit, ExtraWork, ExtraWorkState, Step
from tests import factories, pages
from tests import files as test_files
from tests.subcontractors.conftest import activate_two_factor
from tests.worksites import make

pytestmark = pytest.mark.django_db

BILLABLE, NOT_BILLABLE = ExtraWorkState.BILLABLE, ExtraWorkState.NOT_BILLABLE
DAY = date(2026, 11, 2)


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
        (Decimal("1000"), "Acomptes au-delà du devis</dt><dd>CHF 500.00</dd>"),
        (None, "Saisissez le montant du devis pour le calculer."),
    ):
        site = make.worksite(bureau, name=f"Villa {quote}", quote_amount=quote)
        make.finish(make.step(site, bureau), bureau)
        _deposit(site, bureau, "1500.00", make.today())
        page = office.get(_recap_url(site)).content.decode()
        assert expected in page, quote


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
    assert f'action="{_recap_url(site)}"' in card  # l'erreur d'un champ vide y reste (D-677)
    assert 'name="invoice_reference"' in card and ">Enregistrer<" in card
    assert 'class="card ws-invoice-card fin-recap-invoice"' in page
    url = reverse("worksites:invoice", args=[site.number])
    office.post(url, {"invoice_reference": "FA-2026-0042"})
    page = office.get(_recap_url(site)).content.decode()
    assert 'value="FA-2026-0042"' in page and "Facturé le " in page


def test_works_and_photos_are_signed_author_then_date(office, site, step, bureau, technicien):
    """C-F15, point 22 de f4 dans « décidé contre fait » : un travail signé « date · auteur »
    au récapitulatif, « auteur · date » sur la fiche, et une photo « étape · auteur, date » ;
    un seul ordre partout : l'auteur, la date, puis l'étape. Dans l'onglet « Photos », l'étape est
    le titre au-dessus (R33-4, D-680)."""
    _work(site, technicien, "Vanne fictive", step=step)
    make.photo(site, technicien, step_=step)
    make.finish(step, bureau)
    signed = re.compile(
        r'<p class="hint">Tom Terrain · \d\d\.\d\d\.\d{4}[^<]*? · étape «&nbsp;Colonnes&nbsp;»'
    )
    sheet = reverse("worksites:detail", args=[site.number])
    pages_ = {
        "récapitulatif": office.get(_recap_url(site)),
        "fiche": office.get(sheet),
    }
    for where, response in pages_.items():
        assert signed.search(pages.as_read(response.content.decode())), where
    photos = pages.as_read(office.get(sheet, {"onglet": "photos"}).content.decode())
    title = photos.index('<h3 class="ws-sub ws-gallery-title">Colonnes ')
    assert re.search(r'<p class="hint">Tom Terrain · \d\d\.\d\d\.\d{4}</p>', photos[title:])


# Facturer sans rouvrir la fiche (R38-1, R38-3, R38-6, D-676, D-677) --------------------------


def _read(page: str) -> str:
    """Le texte de la page, sans ses balises, espaces ordinaires."""
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", pages.as_read(page))).split())


class FixedHours:
    def of(self, worksite, now):
        return site_hours.WorksiteHours(
            "96 h", (("Lou Lavabo", "40 h"), ("Tom Terrain", "56 h")), minutes=96 * 60
        )


def test_the_recap_has_the_steps_the_hours_and_the_quote_number(
    office, direction, login_client, site, bureau, technicien
):
    """R38-1 : la feuille imprimée réunit ce qu'il faut pour facturer, avant les travaux en
    plus. Une étape terminée porte le jour où elle l'a été."""
    services.update_worksite(
        site, actor=bureau, quote_reference="DE-ESSAI-7", hours_budget=120, team=[technicien]
    )
    first = make.step(site, bureau, label="Dépose", start=DAY, end=DAY + timedelta(days=2))
    last = make.step(site, bureau, label="Pose", start=DAY + timedelta(days=5))
    gone = make.step(site, bureau, label="Étape retirée", start=DAY + timedelta(days=6))
    services.remove_step(gone, actor=bureau)
    for step, day in ((first, DAY + timedelta(days=1)), (last, DAY + timedelta(days=7))):
        make.finish(step, bureau)
        noon = timezone.make_aware(datetime.combine(day, time(12)))
        Step.objects.filter(pk=step.pk).update(done_at=noon)
    _work(site, technicien, "Vanne fictive", BILLABLE, by=bureau)
    with site_hours.use(FixedHours()):
        for client in (office, login_client(direction)):
            page = client.get(_recap_url(site)).content.decode()
            text = _read(page)
            assert "DE-ESSAI-7" in text and "CHF 12'000.00" in text
            assert "Étapes (2)" in text and "Étape retirée" not in text
            assert re.search(r"Dépose 02\.11 – 04\.11\.2026 .{,40} Terminée le 03\.11\.2026", text)
            assert re.search(r"Pose 07\.11\.2026 .{,40} Terminée le 09\.11\.2026", text)
            assert "96 h sur 120 h (80 %)" in text
            assert "Lou Lavabo 40 h" in text and "Tom Terrain 56 h" in text
            order = [page.index(name) for name in ("fin-recap-steps", "fin-recap-hours")]
            assert order == sorted(order) and order[-1] < page.index("fin-recap-billable")
            pages.assert_absent(page, ("Rentabilité", "Coût horaire", "Main-d'œuvre"))


def test_the_recap_of_a_site_without_hours_or_quote_number(office, site, step, bureau):
    make.finish(step, bureau)
    services.update_worksite(site, actor=bureau, quote_reference="")
    with site_hours.use():
        page = office.get(_recap_url(site)).content.decode()
    assert "fin-recap-hours" not in page  # sans app des heures : aucune carte, jamais 0 h
    assert "Numéro du devis non saisi" in page


def test_a_subcontractor_never_reads_the_recap(login_client, site, bureau):
    guest = factories.subcontractor(factories.company(bureau))
    activate_two_factor(guest)
    make.finish(make.step(site, bureau, team=[guest]), bureau)
    assert login_client(guest).get(_recap_url(site)).status_code == 403


def test_an_empty_reference_is_told_under_its_field(office, site, step, bureau):
    """R38-3 : au récapitulatif, un champ vide menait à la fiche, sans un mot."""
    make.finish(step, bureau)
    for typed in ("", "   "):
        response = office.post(_recap_url(site), {"invoice_reference": typed})
        assert response.status_code == 200
        page = response.content.decode()
        assert "Récapitulatif du chantier" in page
        card = page[page.index('id="ws-invoice-title"') :]
        assert "Écrivez la référence de la facture." in card
        assert 'aria-invalid="true"' in card
    site.refresh_from_db()
    assert site.invoice_reference == ""
    # Sur la fiche, le même refus se dit en haut de la page.
    url = reverse("worksites:invoice", args=[site.number])
    page = office.post(url, {"invoice_reference": ""}, follow=True).content.decode()
    assert "Écrivez la référence de la facture." in page


def test_the_recap_saves_the_reference_and_can_still_erase_it(office, site, step, bureau):
    make.finish(step, bureau)
    card = office.get(_recap_url(site)).content.decode()
    card = card[card.index('id="ws-invoice-title"') :]
    assert f'action="{_recap_url(site)}"' in card
    response = office.post(_recap_url(site), {"invoice_reference": "FA-ESSAI-8"}, follow=True)
    assert response.redirect_chain[-1][0] == reverse("worksites:detail", args=[site.number])
    assert f"Chantier {site.number} facturé (FA-ESSAI-8)." in response.content.decode()
    office.post(_recap_url(site), {"invoice_reference": ""})
    site.refresh_from_db()
    assert site.invoice_reference == "" and not site.is_invoiced


def test_a_technician_never_saves_a_reference_from_the_recap(field, site, step, bureau):
    make.finish(step, bureau)
    assert field.post(_recap_url(site), {"invoice_reference": "FA-1"}).status_code == 403
    site.refresh_from_db()
    assert site.invoice_reference == ""


def test_the_same_reference_on_two_sites_is_saved_and_told(office, site, step, bureau):
    """R38-6 : une facture peut couvrir deux chantiers, une faute de frappe aussi."""
    make.finish(step, bureau)
    others = []
    for name in ("Villa Jumelle", "Villa Triplée"):
        other = make.worksite(bureau, name=name)
        make.finish(make.step(other, bureau), bureau)
        services.set_invoice(other, "RE-ESSAI-31", actor=bureau)
        others.append(other.number)
    response = office.post(_recap_url(site), {"invoice_reference": "re-essai-31"}, follow=True)
    site.refresh_from_db()
    assert site.invoice_reference == "re-essai-31"
    text = _read(response.content.decode())
    assert f"Cette référence est déjà celle de {others[0]} et {others[1]}." in text
