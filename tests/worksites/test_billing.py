"""Fin du chantier et facturation (US7, FR-060 à FR-062, D-224)."""

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.core.bexio_page import NEW_INVOICE_URL
from apps.core.models import AuditEntry
from apps.worksites import extras, services
from apps.worksites.models import Worksite
from apps.worksites.provider import PROVIDER
from tests import pages
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture
def finished(bureau):
    site = make.worksite(bureau, name="Villa Terminée")
    make.finish(make.step(site, bureau, start=make.today()), bureau)
    return site


def test_invoice_reference_needs_a_finished_worksite(bureau):
    site = make.worksite(bureau)
    with pytest.raises(ValidationError, match="pas terminé"):
        services.set_invoice(site, "FA-1", actor=bureau)
    make.step(site, bureau)
    with pytest.raises(ValidationError, match="pas terminé"):
        services.set_invoice(site, "FA-1", actor=bureau)


def test_invoice_set_corrected_and_cleared_in_the_journal(finished, bureau):
    assert services.set_invoice(finished, "  FA-2026-  31 ", actor=bureau)
    finished.refresh_from_db()
    assert finished.invoice_reference == "FA-2026- 31"
    assert finished.invoiced_by == bureau and finished.invoiced_at is not None
    assert not services.set_invoice(finished, "FA-2026- 31", actor=bureau)
    assert services.set_invoice(finished, "FA-2026-32", actor=bureau)
    assert services.set_invoice(finished, "", actor=bureau)
    finished.refresh_from_db()
    assert finished.invoiced_at is None and finished.invoiced_by is None
    values = list(
        AuditEntry.objects.filter(action="worksite.invoice", object_id=finished.pk)
        .order_by("pk")
        .values_list("old_value", "new_value")
    )
    assert values == [("", "FA-2026- 31"), ("FA-2026- 31", "FA-2026-32"), ("FA-2026-32", "")]


def test_cancel_and_restore(finished, bureau):
    site = make.worksite(bureau, name="Villa Annulée")
    step = make.step(site, bureau)
    assert services.cancel(site, actor=bureau)
    assert not services.cancel(site, actor=bureau)
    with pytest.raises(ValidationError, match="annulé"):
        services.update_worksite(site, actor=bureau, name="Autre")
    with pytest.raises(ValidationError, match="annulé"):
        services.set_invoice(site, "FA-1", actor=bureau)
    assert services.restore(site, actor=bureau)
    site.refresh_from_db()
    assert site.cancelled_at is None and site.steps.get() == step  # tel qu'il était
    services.set_invoice(finished, "FA-9", actor=bureau)
    with pytest.raises(ValidationError, match="facturé ne s'annule pas"):
        services.cancel(finished, actor=bureau)


def test_finished_worksite_is_to_invoice_until_its_reference(office, finished, bureau):
    page = office.get(reverse("billing:to_invoice")).content.decode()
    assert "Chantiers terminés (1)" in page and "Villa Terminée" in page
    home = office.get(reverse("home")).content.decode()
    assert '<span class="count">1</span> <span class="label">À facturer</span>' in home
    services.set_invoice(finished, "FA-12", actor=bureau)
    page = office.get(reverse("billing:to_invoice")).content.decode()
    assert "Chantiers terminés (0)" in page and "Villa Terminée" not in page


def test_a_finished_worksite_opens_bexio_and_keeps_the_way_to_its_reference(office, finished):
    """D-865 : comme une intervention ; rien du chantier ne part dans l'adresse de bexio."""
    page = office.get(reverse("billing:to_invoice")).content.decode()
    box = page[page.index('id="chantiers-a-facturer"') :]
    link = f'<a class="button secondary" href="{NEW_INVOICE_URL}" target="_blank" rel="noopener">'
    assert link in box
    assert f'Facturer<span class="visually-hidden"> le chantier {finished.name} dans bexio' in box
    sheet = reverse("worksites:detail", args=[finished.number])
    assert f'href="{sheet}#ws-invoice-title">Noter la facture<' in box
    assert 'id="ws-invoice-title"' in office.get(sheet).content.decode()


def test_reopening_a_step_takes_it_out_of_to_invoice(office, finished, bureau):
    services.reopen_step(finished.steps.get(), actor=bureau)
    found = PROVIDER.office(make.today(), boxes=False)
    assert (found.to_invoice, found.running) == (0, 1)
    page = office.get(reverse("billing:to_invoice")).content.decode()
    assert "Chantiers terminés (0)" in page and "Villa Terminée" not in page
    home = office.get(reverse("home")).content.decode()
    assert '<span class="count">0</span> <span class="label">À facturer</span>' in home
    sheet = office.get(reverse("worksites:detail", args=[finished.number])).content.decode()
    assert '<span class="status status--ok ws-state ws-state--running">En cours</span>' in sheet


def test_invoice_view_and_its_messages(office, finished):
    url = reverse("worksites:invoice", args=[finished.number])
    response = office.post(url, {"invoice_reference": "FA-77"}, follow=True)
    assert "facturé (FA-77)" in response.content.decode()
    assert Worksite.objects.get(pk=finished.pk).invoice_reference == "FA-77"
    response = office.post(url, {"invoice_reference": ""}, follow=True)
    assert "Référence de facture effacée" in response.content.decode()


def test_field_sees_finished_never_invoiced(login_client, technicien, finished, bureau):
    finished.team.add(technicien)
    services.set_invoice(finished, "FA-55", actor=bureau)
    client = login_client(technicien)
    for url in (
        reverse("worksites:list") + "?etat=termines",
        reverse("worksites:detail", args=[finished.number]),
    ):
        page = client.get(url).content.decode()
        assert "Terminé" in page
        pages.assert_absent(page, ("Facturé", "facturé", "FA-55", "À facturer", "facture"), url)


# Travaux supplémentaires dans « À facturer » (lot F7, US3 ; T020, SC-002) ----------------------


def _to_invoice(office) -> str:
    return pages.as_read(office.get(reverse("billing:to_invoice")).content.decode())


def _line(page: str) -> str:
    start = page.index('<li class="fin-line">')
    return page[start : page.index("</li>", start)]


def _work(site, actor, text, state=None, *, by=None):
    work = extras.add(site, actor=actor, text=text)
    if state:
        extras.classify(work, state, actor=by or actor)
    return work


def test_the_line_counts_works_and_its_recap_link_follows_it(office, finished, bureau):
    _work(finished, bureau, "Vanne fictive", "billable")
    _work(finished, bureau, "Siphon fictif")
    _work(finished, bureau, "Raccord fictif")
    _work(finished, bureau, "Nettoyage fictif", "not_billable")
    gone = _work(finished, bureau, "Retiré fictif", "billable")
    extras.remove(gone, actor=bureau)
    line = _line(_to_invoice(office))
    assert "1 travail supplémentaire à facturer · 2 à décider" in line
    detail = reverse("worksites:detail", args=[finished.number])
    recap = reverse("worksites:recap", args=[finished.number])
    assert line.startswith(f'<li class="fin-line"><a class="dash-row" href="{detail}">')
    # La ligne se ferme avant ses liens (« Récapitulatif », « Facturer », « Noter la facture ») :
    # aucun lien dans un lien.
    assert line.count("<a ") == 4 and line.index("</a>") < line.index(f'href="{recap}"')
    assert "Récapitulatif" in line


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (("billable", "billable"), "2 travaux supplémentaires à facturer"),
        ((None,), "1 travail supplémentaire à décider"),
        ((None, None), "2 travaux supplémentaires à décider"),
    ],
)
def test_counts_are_written_with_their_plurals(office, finished, bureau, states, expected):
    for rank, state in enumerate(states):
        _work(finished, bureau, f"Travail fictif {rank}", state)
    assert expected in _line(_to_invoice(office))


def test_a_site_without_billable_work_writes_no_count(office, finished, bureau):
    _work(finished, bureau, "Nettoyage fictif", "not_billable")
    line = _line(_to_invoice(office))
    assert "fin-line-extras" not in line and "à facturer" not in line


def test_an_invoiced_site_is_listed_apart_until_its_late_work_is_classified(
    office, finished, bureau
):
    services.set_invoice(finished, "FA-13", actor=bureau)
    work = _work(finished, bureau, "Fuite fictive après la facture")
    page = _to_invoice(office)
    # Mots de la relecture du bureau (G9, D-443), puis de la recette (R38-5, D-673).
    assert "Chantiers terminés (0)" in page
    assert "Travaux pas compris dans la facture (1)" in page
    late = "1 travail supplémentaire à décider</span></span>"
    assert f'{late}<span class="status status--warn">À décider<' in page
    assert f'href="{reverse("worksites:detail", args=[finished.number])}"' in page
    home = office.get(reverse("home")).content.decode()
    assert '<span class="count">0</span> <span class="label">À facturer</span>' in home
    # À facturer en plus : encore dans la liste ; décidé autrement, il n'y est plus.
    extras.classify(work, "billable", actor=bureau)
    late = "1 travail supplémentaire à facturer</span></span>"
    assert f'{late}<span class="status status--due">À facturer<' in _to_invoice(office)
    extras.classify(work, "not_billable", actor=bureau)
    assert "pas compris dans la facture" not in _to_invoice(office)


def test_the_billing_page_reads_a_fixed_number_of_queries(office, bureau):
    """20 chantiers terminés avec leurs travaux : autant de requêtes qu'avec un seul."""

    def count():
        with CaptureQueriesContext(connection) as queries:
            assert office.get(reverse("billing:to_invoice")).status_code == 200
        return len(queries)

    def finished_site(rank):
        site = make.worksite(bureau, name=f"Villa fictive {rank}")
        make.finish(make.step(site, bureau), bureau)
        _work(site, bureau, f"Travail fictif {rank}", "billable")
        _work(site, bureau, f"Autre travail fictif {rank}")

    finished_site(0)
    small = count()
    for rank in range(1, 20):
        finished_site(rank)
    assert count() == small
