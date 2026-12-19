"""Fin du chantier et facturation (US7, FR-060 à FR-062, D-224)."""

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.worksites import services
from apps.worksites.models import Worksite
from apps.worksites.provider import PROVIDER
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


def test_reopening_a_step_takes_it_out_of_to_invoice(office, finished, bureau):
    services.reopen_step(finished.steps.get(), actor=bureau)
    found = PROVIDER.office(make.today(), boxes=False)
    assert (found.to_invoice, found.running) == (0, 1)
    page = office.get(reverse("billing:to_invoice")).content.decode()
    assert "Chantiers terminés (0)" in page and "Villa Terminée" not in page
    home = office.get(reverse("home")).content.decode()
    assert '<span class="count">0</span> <span class="label">À facturer</span>' in home
    sheet = office.get(reverse("worksites:detail", args=[finished.number])).content.decode()
    assert '<span class="status status--ok ws-state">En cours</span>' in sheet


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
        for word in ("Facturé", "facturé", "FA-55", "À facturer", "facture"):
            assert word not in page, (url, word)
