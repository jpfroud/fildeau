"""« À facturer » au bureau, « Terminée » au terrain (recette R22-6, D-798).

« Terminée » et « Facturée » avaient la même pastille verte : rien ne disait ce qu'il restait à
facturer. Au bureau, une intervention terminée pas encore facturée porte partout la pastille jaune
« À facturer » ; l'ouvrier et le sous-traitant n'en voient jamais rien. Lieux inventés.
"""

from html import unescape

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions import tracking
from apps.interventions.models import BILLING_STATUSES, Intervention, Status
from tests import factories

from .searches import SUIVI

pytestmark = pytest.mark.django_db

DUE = '<span class="status status--due">À facturer</span>'
INVOICED = '<span class="status status--ok status--check">Facturée</span>'
DONE = ">Terminée<"


@pytest.fixture
def job(bureau, technicien):
    job = factories.planned(bureau, [technicien], timezone.localdate())
    factories.force_status(job, "terminee")
    return job


def _read(client, url, **params) -> str:
    response = client.get(url, params)
    assert response.status_code == 200, url
    return unescape(response.content.decode())


def _office_pages(job):
    building = job.location.building
    day = {"jour": f"{timezone.localdate():%Y-%m-%d}"}
    return [
        (reverse("interventions:detail", args=[job.number]), {}),
        (SUIVI, {"etat": "toutes"}),
        (reverse("search"), {"q": job.number}),
        (reverse("planning:day"), day),
        (reverse("directory:building", args=[building.pk]), {}),
        (reverse("billing:to_invoice"), {}),
    ]


def test_a_finished_work_waits_for_its_invoice_everywhere_at_the_office(login_client, bureau, job):
    client = login_client(bureau)
    for url, params in _office_pages(job):
        page = _read(client, url, **params)
        assert DUE in page and DONE not in page, url


@pytest.mark.parametrize("role", ["bureau", "direction"])
def test_an_invoiced_work_stays_green_with_its_check(request, login_client, job, role):
    factories.force_status(job, "facturee")
    client = login_client(request.getfixturevalue(role))
    for url, params in _office_pages(job)[:-1]:
        page = _read(client, url, **params)
        assert INVOICED in page and DUE not in page, url


def test_the_filter_and_the_file_say_the_same_word(login_client, bureau, job):
    """L'état choisi, sa pastille et la colonne du fichier ; l'adresse de la page ne change pas."""
    page = _read(login_client(bureau), SUIVI, etat="terminee")
    assert '<option value="terminee" selected>À facturer</option>' in page and DUE in page
    (found,) = tracking.filter_interventions(Intervention.objects.all(), {"etat": "terminee"})
    assert found == job and tracking.row(found)[5] == "À facturer"
    assert dict(tracking.STATES)["facturee"] == "Facturée"


@pytest.mark.parametrize("status", [Status.TERMINEE, *BILLING_STATUSES])
def test_the_field_worker_never_reads_it(login_client, technicien, job, status):
    factories.force_status(job, status)
    client = login_client(technicien)
    seen = 0
    for name, args in (("home", []), ("field:detail", [job.number])):
        page = _read(client, reverse(name, args=args))
        assert "À facturer" not in page and "status--due" not in page, name
        seen += "Terminée" in page
    assert seen


def test_a_subcontractor_never_reads_it(login_client, direction, job):
    worker = factories.subcontractor(factories.company(direction))
    client = login_client(worker)
    page = client.get(reverse("home"), follow=True)
    assert "À facturer" not in unescape(page.content.decode())
    for url, params in _office_pages(job):
        response = client.get(url, params)
        assert response.status_code in (403, 404), url
        assert "À facturer" not in unescape(response.content.decode()), url
