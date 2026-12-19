"""Historique d'un entretien (US4, FR-015, FR-017, D-253) : demandes créées, journal en
français simple, encadré de la fiche de la demande et son journal."""

import datetime

import pytest
from django.urls import reverse

from apps.core.audit import record
from apps.interventions.models import Intervention, Kind
from apps.maintenance import generate, services
from tests import factories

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
    page = (
        login_client(bureau).get(reverse("maintenance:detail", args=[served.pk])).content.decode()
    )
    assert f"Demande {job.number}</a> · échéance du 15.07.2027" in page
    assert "Modifié : Objet : Détartrage du chauffe-eau → Contrôle annuel" in page
    assert "Demande non créée : Échéance du 15.01.2028" in page
    assert "Basile Bureau" in page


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
