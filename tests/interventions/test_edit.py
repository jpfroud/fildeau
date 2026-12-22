"""Modification d'une demande : bon reçu plus tard, journal, modification simultanée.

FR-025 (B-78), FR-044 pour cet écran, FR-047.
"""

from datetime import date

import pytest
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.interventions import billing
from apps.notifications.models import Kind as Alert
from apps.notifications.models import Notification
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _form(intervention, **changes):
    """Formulaire tel que l'écran de modification l'envoie, avec les éléments déjà choisis."""
    data = {
        "requester_id": intervention.requester_id,
        "invoice_id": intervention.invoice_recipient_id or "",
        "building_id": intervention.location.building_id,
        "location_id": intervention.location_id,
        "location_kind": intervention.location.kind,
        "contact_id": intervention.onsite_contact_id or "",
        "contact_role": intervention.onsite_contact_role,
        "description": intervention.description,
        "priority": intervention.priority,
        "work_order_ref": intervention.work_order_ref,
        "version": intervention.version,
    }
    return {key: value for key, value in {**data, **changes}.items() if value is not None}


def test_edit_form_shows_the_current_choices(office, bureau):
    intervention = factories.intervention(bureau)
    page = office.get(reverse("interventions:update", args=[intervention.number])).content.decode()
    assert f'name="requester_id" value="{intervention.requester_id}"' in page
    assert f'name="location_id" value="{intervention.location_id}"' in page
    assert f'name="version" value="{intervention.version}"' in page


def test_work_order_reference_added_later(office, bureau):
    intervention = factories.intervention(bureau)
    url = reverse("interventions:update", args=[intervention.number])

    response = office.post(url, _form(intervention, work_order_ref="BON-ESSAI-42"))

    assert response.status_code == 302
    assert response.url == reverse("interventions:detail", args=[intervention.number])
    intervention.refresh_from_db()
    assert intervention.work_order_ref == "BON-ESSAI-42"
    assert intervention.version == 2
    entry = AuditEntry.objects.get(action="intervention.update")
    assert (entry.object_type, entry.object_id) == ("intervention", str(intervention.pk))
    assert (entry.field, entry.old_value, entry.new_value) == ("work_order_ref", "", "BON-ESSAI-42")
    assert entry.actor == bureau


def test_each_changed_element_is_journaled_with_before_and_after(office, bureau):
    intervention = factories.intervention(bureau, description="Fuite")
    other_place = factories.location(floor="4", designation="41")
    office.post(
        reverse("interventions:update", args=[intervention.number]),
        _form(
            intervention,
            description="Fuite importante",
            priority="urgent",
            building_id=other_place.building_id,
            location_id=other_place.pk,
        ),
    )
    changes = {
        entry.field: (entry.old_value, entry.new_value)
        for entry in AuditEntry.objects.filter(action="intervention.update")
    }
    assert changes["description"] == ("Fuite", "Fuite importante")
    assert changes["priority"] == ("Normale", "Urgente")
    assert changes["location"] == (str(intervention.location), str(other_place))


def test_nothing_changed_writes_nothing(office, bureau):
    intervention = factories.intervention(bureau)
    office.post(reverse("interventions:update", args=[intervention.number]), _form(intervention))
    intervention.refresh_from_db()
    assert intervention.version == 1
    assert not AuditEntry.objects.filter(action="intervention.update").exists()


def test_simultaneous_change_is_refused_without_overwriting(
    office, login_client, bureau, direction
):
    intervention = factories.intervention(bureau, description="Version de départ")
    url = reverse("interventions:update", args=[intervention.number])
    stale = _form(intervention)  # les deux écrans sont ouverts sur la version 1

    first = login_client(direction).post(
        url, {**stale, "description": "Correction de la Direction"}
    )
    second = office.post(url, {**stale, "description": "Correction du Bureau"})

    assert first.status_code == 302
    assert second.status_code == 200
    assert "modifiée par quelqu&#x27;un d&#x27;autre" in second.content.decode()
    intervention.refresh_from_db()
    assert intervention.description == "Correction de la Direction"
    assert intervention.version == 2


# Lieu changé d'une intervention planifiée (constat R27-2, même règle que D-600, D-622) -------

DAY = date(2026, 3, 10)


def _alerts(user) -> list[tuple[str, str]]:
    notes = Notification.objects.filter(recipient=user).order_by("pk")
    return list(notes.values_list("kind", "text"))


def _move(office, job, place):
    job.refresh_from_db()
    office.post(
        reverse("interventions:update", args=[job.number]),
        _form(job, building_id=place.building_id, location_id=place.pk),
    )
    job.refresh_from_db()
    assert job.location_id == place.pk


def test_a_new_place_tells_the_workers_a_new_description_does_not(office, bureau, technicien):
    """Ses intervenants reçoivent « déplacée », sorte existante, avec le nouveau lieu dans la
    cloche ; l'appareil ne dit que la sorte et le numéro. L'auteur n'est pas prévenu. La
    description, le contact et la personne à facturer ne préviennent personne."""
    job = factories.planned(bureau, [technicien], DAY)
    place = factories.location(
        factories.building(street="Rue Fictive", number="4"), floor="2", designation="21"
    )
    _move(office, job, place)
    assert _alerts(technicien)[1:] == [
        (
            Alert.MOVED,
            f"Intervention n° {job.number} déplacée : nouveau lieu, Rue Fictive 4 ({place.place})",
        )
    ]
    assert _alerts(bureau) == []
    contact = factories.person(name="Léa Fictive")
    payer = factories.requester(name="Gérance Fictive SA")
    office.post(
        reverse("interventions:update", args=[job.number]),
        _form(
            job,
            description="Fuite plus grande",
            contact_id=contact.pk,
            invoice_id=payer.pk,
        ),
    )
    job.refresh_from_db()
    assert (job.onsite_contact_id, job.invoice_recipient_id) == (contact.pk, payer.pk)
    assert len(_alerts(technicien)) == 2


def test_a_new_place_of_a_finished_intervention_tells_nobody(office, bureau, technicien):
    job = factories.planned(bureau, [technicien], DAY)
    billing.apply(job, billing.COMPLETE, actor=bureau, version=job.version)
    _move(office, job, factories.location())
    assert [kind for kind, _ in _alerts(technicien)] == [Alert.ASSIGNED]
