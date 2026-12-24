"""Historique d'un entretien (US4, FR-015, FR-017, D-253) : demandes créées, journal en
français simple, encadré de la fiche de la demande et son journal."""

import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.core.audit import record
from apps.interventions.models import Intervention, Kind, Status
from apps.maintenance import generate, services
from tests import factories, pages

pytestmark = pytest.mark.django_db

D = datetime.date


@pytest.fixture
def served(bureau, today):
    """Entretien dont le passage du 01.07.2027 a créé la demande de l'échéance du 15.07."""
    rule = factories.maintenance_rule(bureau, first_due=D(2027, 7, 15), counts_from=D(2027, 6, 1))
    generate.run(D(2027, 7, 1))
    rule.refresh_from_db()
    return rule


def test_the_detail_lists_created_requests_and_the_journal(login_client, bureau, served, today):
    job = Intervention.objects.get(kind=Kind.ENTRETIEN)
    services.update_rule(
        served.pk,
        actor=bureau,
        version=served.version,
        location=served.location,
        requester=served.requester,
        subject="Contrôle annuel",
        description=served.description,
        every=served.every,
        unit=served.unit,
        next_due=services.next_due(served),
        ends_on=None,
        lead_days=served.lead_days,
        today=today,
    )
    record(
        "maintenance.failed",
        object_type=services.OBJECT_TYPE,
        object_id=served.pk,
        field="due_date",
        new_value="2028-01-15",
    )
    later = factories.occurrence(served, D(2028, 1, 15)).intervention
    page = pages.as_read(
        login_client(bureau).get(reverse("maintenance:detail", args=[served.pk])).content.decode()
    )
    created = f"{timezone.localtime(job.created_at):%d.%m.%Y}"
    first = f"Intervention {job.number}</a> · échéance du 15.07.2027 · créée le {created} · "
    assert first in page
    # La plus récente d'abord, avec son statut actuel.
    assert page.index(f"Intervention {later.number}</a> · échéance du 15.01.2028") < page.index(
        first
    )
    assert "À planifier</span>" in page
    assert "Modifié : Objet : Détartrage du chauffe-eau → Contrôle annuel · Basile Bureau" in page
    assert "Demande non créée : Échéance du 15.01.2028 · Système" in page


def test_the_detail_reads_a_fixed_number_of_times(login_client, bureau, served, today):
    office = login_client(bureau)

    def count():
        with CaptureQueriesContext(connection) as queries:
            office.get(reverse("maintenance:detail", args=[served.pk]))
        return len(queries)

    few = count()
    for month in range(1, 13):
        factories.occurrence(served, D(2029, month, 1))
        record(
            "maintenance.failed",
            object_type=services.OBJECT_TYPE,
            object_id=served.pk,
            field="due_date",
            new_value=f"2029-{month:02d}-01",
        )
    assert count() == few


def test_the_request_journal_says_it_came_from_the_rule(login_client, bureau, served, today):
    job = Intervention.objects.get(kind=Kind.ENTRETIEN)
    page = login_client(bureau).get(reverse("interventions:journal", args=[job.number]))
    content = page.content.decode()
    assert "Créée par l&#x27;entretien périodique" in content or (
        "Créée par l'entretien périodique" in content
    )
    assert f"15.07.2027 (entretien n° {served.pk})" in content


def test_the_request_box_links_back_to_the_rule(login_client, bureau, served, today):
    job = Intervention.objects.get(kind=Kind.ENTRETIEN)
    page = login_client(bureau).get(reverse("interventions:detail", args=[job.number]))
    content = page.content.decode()
    assert "Entretien périodique" in content and "Échéance le 15.07.2027." in content
    assert reverse("maintenance:detail", args=[served.pk]) in content


def test_a_finished_request_reads_to_bill_and_a_billed_one_has_a_check(
    login_client, bureau, served, today
):
    """Rang 21 (précise la décision 19 du plan du bureau) : « À facturer » en vert-jaune pour une
    demande terminée, « Facturée » en vert avec une coche."""
    job = Intervention.objects.get(kind=Kind.ENTRETIEN)
    later = factories.occurrence(served, D(2028, 1, 15)).intervention
    Intervention.objects.filter(pk=job.pk).update(status=Status.TERMINEE)
    Intervention.objects.filter(pk=later.pk).update(
        status=Status.FACTUREE, invoice_ref="F-2028-001"
    )
    page = (
        login_client(bureau).get(reverse("maintenance:detail", args=[served.pk])).content.decode()
    )
    assert '<span class="status status--due">À facturer</span>' in page
    assert '<span class="status status--ok status--check">Facturée</span>' in page


def test_the_detail_shows_ten_lines_then_see_all(login_client, bureau, served, today):
    """Décision 9 : dix demandes et dix lignes de journal, puis « Voir tout » ; le lien d'une
    carte garde l'autre ouverte."""
    for month in range(1, 13):
        factories.occurrence(served, D(2029, month, 1))
        record(
            "maintenance.failed",
            object_type=services.OBJECT_TYPE,
            object_id=served.pk,
            field="due_date",
            new_value=f"2029-{month:02d}-01",
        )
    office = login_client(bureau)
    url = reverse("maintenance:detail", args=[served.pk])

    def cards(page: str) -> tuple[str, str]:
        requests = page[page.index('<ul class="rule-requests">') :]
        journal = page[page.index('<ul class="rule-journal">') :]
        return requests[: requests.index("</ul>")], journal[: journal.index("</ul>")]

    page = office.get(url).content.decode()
    requests, journal = cards(page)
    assert requests.count("<li>") == 10 and journal.count("<li>") == 10
    assert "échéance du 01.12.2029" in requests and "échéance du 15.07.2027" not in requests
    assert 'href="?demandes=tout#demandes-creees">Voir tout' in page
    assert 'href="?journal=tout#journal-entretien">Voir tout' in page
    every = office.get(url, {"demandes": "tout"}).content.decode()
    requests, journal = cards(every)
    assert requests.count("<li>") == 13 and journal.count("<li>") == 10
    assert "échéance du 15.07.2027" in requests
    assert 'href="?demandes=tout&amp;journal=tout#journal-entretien">Voir tout' in every
    assert (
        "#demandes-creees"
        not in every.split('<ul class="rule-requests">')[1].split("</section>")[0]
    )
