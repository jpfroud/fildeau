"""Droits de L4 : tests négatifs (T150 ; FR-004, FR-005, US5-8, CA-4, SC-004, D-046).

Un technicien n'ouvre aucun écran de contrôle ni de facturation, même par adresse directe et
même pour une intervention qui lui est affectée ; rien ne change quand il envoie un formulaire.
Sur ses écrans, une intervention facturée ou non facturable est « Terminée », sans référence
ni motif ; une intervention annulée n'existe plus pour lui (404).
"""

import html
import uuid
from datetime import date, time

import pytest
from django.http import Http404
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.interventions import billing, fieldwork
from apps.interventions.models import Intervention, MaterialLine, TimeEntry
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
LISTS = ["billing:to_invoice", "billing:to_reschedule", "billing:tracking"]
PER_INTERVENTION = ["status", "hours", "material", "report", "journal"]
PER_LINE = ["hours_correct", "hours_remove", "material_correct", "material_remove"]
HIDDEN = (
    factories.INVOICE_REF,
    factories.CLOSING_REASON,
    "Facturée",
    "Non facturable",
    "À facturer",
    "facturer",
    "Référence de facture",
    "Statut et facturation",
    "Journal",
)
FIELD_PAGES = ["detail", "hours", "material", "photos", "report", "end", "visit"]


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def mine(bureau, technicien):
    """Intervention affectée au technicien, avec des heures et du matériel."""
    intervention = factories.planned(bureau, [technicien], MONDAY)
    TimeEntry.objects.create(
        intervention=intervention,
        worker=technicien,
        entered_by=technicien,
        day=MONDAY,
        start_time=time(8),
        end_time=time(10),
    )
    MaterialLine.objects.create(
        intervention=intervention, quantity=1, unit="pce", label="Joint", added_by=technicien
    )
    return intervention


def _office_urls(intervention):
    entry = TimeEntry.objects.get(intervention=intervention)
    line = MaterialLine.objects.get(intervention=intervention)
    urls = [reverse(name) for name in LISTS]
    urls += [
        reverse(f"interventions:{name}", args=[intervention.number]) for name in PER_INTERVENTION
    ]
    for name in PER_LINE:
        pk = entry.pk if name.startswith("hours") else line.pk
        urls.append(reverse(f"interventions:{name}", args=[intervention.number, pk]))
    return urls


def _state(intervention):
    current = Intervention.objects.get(pk=intervention.pk)
    return (
        current.status,
        current.version,
        current.invoice_ref,
        current.closing_reason,
        current.report,
        list(TimeEntry.objects.values_list("pk", "removed_at")),
        list(MaterialLine.objects.values_list("pk", "removed_at")),
        AuditEntry.objects.count(),
    )


@pytest.mark.parametrize("status", ["planifiee", "terminee", "a_poursuivre"])
def test_every_l4_screen_is_refused_to_the_technician(login_client, technicien, mine, status):
    factories.force_status(mine, status)
    client = login_client(technicien)
    before = _state(mine)
    for url in _office_urls(mine):
        assert client.get(url).status_code == 403, url
        response = client.post(
            url,
            {
                "action": billing.INVOICE,
                "invoice-version": before[1],
                "invoice-reference": "FA-1",
                "version": before[1],
                "text": "Changé",
                "day": "2026-12-14",
                "duration": "1:00",
                "quantity": "3",
                "unit": "pce",
                "label": "Joint",
            },
        )
        assert response.status_code == 403, url
    assert _state(mine) == before


def test_every_l4_screen_opens_for_the_office(login_client, bureau, direction, mine):
    for user in (bureau, direction):
        client = login_client(user)
        for url in _office_urls(mine):
            if url.endswith("/retirer/"):
                continue
            assert client.get(url).status_code == 200, (user.username, url)


@pytest.mark.parametrize("name", FIELD_PAGES)
@pytest.mark.parametrize("status", ["facturee", "non_facturable"])
def test_field_pages_show_completed_without_billing(login_client, technicien, mine, name, status):
    factories.force_status(mine, status)
    response = login_client(technicien).get(
        reverse(f"field:{name}", args=[mine.number]), follow=True
    )
    page = html.unescape(response.content.decode())
    assert response.status_code == 200
    for text in HIDDEN:
        assert text not in page, (name, status, text)
    if name == "detail":
        assert "Terminée" in page


def test_planning_and_home_show_no_billing(login_client, technicien, mine):
    factories.force_status(mine, "facturee")
    client = login_client(technicien)
    for url in (reverse("field:planning"), reverse("field:week"), reverse("home")):
        page = html.unescape(client.get(url).content.decode())
        for text in HIDDEN:
            assert text not in page, (url, text)


def test_cancelled_intervention_disappears_for_the_technician(
    login_client, bureau, technicien, mine
):
    mine.refresh_from_db()
    billing.apply(
        mine, billing.CANCEL, actor=bureau, version=mine.version, reason="Retirée par la régie"
    )
    client = login_client(technicien)
    for name in FIELD_PAGES:
        assert client.get(reverse(f"field:{name}", args=[mine.number])).status_code == 404, name
    for url in (reverse("field:planning"), reverse("field:week"), reverse("home")):
        page = html.unescape(client.get(url).content.decode())
        assert mine.number not in page and "Annulée" not in page, url
    with pytest.raises(Http404):
        fieldwork.record_hours(
            mine,
            actor=technicien,
            token=uuid.uuid4(),
            day=MONDAY,
            workers=[technicien],
            duration_minutes=30,
        )


def test_reactivated_intervention_stays_hidden_until_planned(
    login_client, bureau, technicien, mine
):
    mine.refresh_from_db()
    billing.apply(mine, billing.CANCEL, actor=bureau, version=mine.version, reason="Doublon")
    mine.refresh_from_db()
    billing.apply(mine, billing.REACTIVATE, actor=bureau, version=mine.version)
    detail = reverse("field:detail", args=[mine.number])
    assert login_client(technicien).get(detail).status_code == 404


def test_new_routes_are_all_office_only():
    from tests.test_access_inventory import ROUTES

    policies = {name: pattern.callback.access_policy for name, pattern in ROUTES}
    names = LISTS + [f"interventions:{name}" for name in PER_INTERVENTION + PER_LINE]
    assert {policies[name] for name in names} == {"office"}
