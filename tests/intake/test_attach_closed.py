"""Bon rattaché à une intervention annulée ou facturée : à confirmer (D-901) ; bon supprimé pendant
la saisie : ce qui est écrit n'est pas perdu (D-902). Données fictives."""

import html
import uuid

import pytest
from django.urls import reverse

from apps.intake import services
from apps.intake.models import OrderStatus
from apps.interventions.models import Intervention
from tests import factories
from tests.interventions.test_create_once import PHONE_CALL

from . import samples
from .conftest import upload

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def order(bureau):
    pdf = upload(samples.text_pdf("Bon n° NEUVE-2", "Travaux : fuite"), "b.pdf")
    return services.store([services.prepare(pdf)], source="depot", actor=bureau)[0]


def _attach(office, order, job, **more):
    data = {"demande": job.number, "work_order_ref": "NEUVE-2", **more}
    response = office.post(reverse("intake:attach", args=[order.pk]), data)
    order.refresh_from_db()
    job.refresh_from_db()
    return html.unescape(response.content.decode())


@pytest.mark.parametrize(("status", "word"), [("annulee", "annulée"), ("facturee", "facturée")])
def test_a_closed_intervention_is_asked_first(office, bureau, order, status, word):
    job = factories.intervention(bureau, work_order_ref="ANCIENNE-1")
    factories.force_status(job, status)
    page = _attach(office, order, job)
    assert f"L'intervention {job.number} est {word}" in page
    assert (order.status, job.work_order_ref) == (OrderStatus.A_TRAITER, "ANCIENNE-1")
    other = factories.intervention(bureau)
    _attach(office, order, job, closed=other.number)  # accord donné pour une autre
    assert order.status == OrderStatus.A_TRAITER
    _attach(office, order, job, closed=job.number)
    assert (order.status, job.work_order_ref) == (OrderStatus.RATTACHE, "NEUVE-2")


def test_an_open_intervention_is_not_asked(office, bureau, order):
    _attach(office, order, factories.intervention(bureau))
    assert order.status == OrderStatus.RATTACHE


def test_what_was_written_survives_a_removed_order(office, bureau, order):
    services.delete(order, actor=bureau)
    data = PHONE_CALL | {"token": str(uuid.uuid4()), "description": "Joint à changer, sonner deux"}
    url = reverse("intake:create_request", args=[order.pk or 1])
    response = office.post(url, data)
    page = html.unescape(response.content.decode())
    assert response.status_code == 409
    assert "Ce bon a été supprimé" in page and "Joint à changer, sonner deux" in page
    assert not Intervention.objects.exists()
