"""Liste « Demandes » et historiques des lieux (FR-029, FR-030, D-021, CA-9, US2-8, US2-9)."""

from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.directory import services as directory_services
from apps.interventions.models import Intervention
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _aged(intervention, days):
    Intervention.objects.filter(pk=intervention.pk).update(
        created_at=timezone.now() - timedelta(days=days)
    )
    return intervention


def _order(page, interventions):
    return sorted(interventions, key=lambda item: page.index(item.number))


def test_urgent_requests_come_first_then_the_oldest(office, bureau):
    old_normal = _aged(factories.intervention(bureau, description="Ancienne"), 10)
    new_normal = _aged(factories.intervention(bureau, description="Récente"), 1)
    urgent = _aged(factories.intervention(bureau, priority="urgent", description="Urgente"), 2)

    page = office.get(reverse("interventions:list")).content.decode()

    assert _order(page, [old_normal, new_normal, urgent]) == [urgent, old_normal, new_normal]
    assert page.count('class="badge urgent"') == 2  # la carte et la rangée du bureau


def test_requests_are_only_what_is_not_planned_yet(office, bureau, technicien):
    """Décision 27 : « Demandes », ce qui n'est pas encore planifié ; le reste est au Suivi."""
    waiting = factories.intervention(bureau, description="Pas encore planifiée")
    planned = factories.planned(bureau, [technicien], timezone.localdate() + timedelta(days=2))

    page = office.get(reverse("interventions:list")).content.decode()

    assert waiting.number in page and planned.number not in page
    assert f'href="{reverse("billing:tracking")}">Suivi</a>' in page


def test_one_card_per_row_from_the_work_to_the_requester(office, bureau):
    """Relecture de l'iPhone (R-131) : la même carte partout ; l'objet en titre, l'état, puis la
    réception (sans rendez-vous), l'adresse, le numéro et le demandeur, dans cet ordre."""
    item = factories.intervention(bureau, description="Robinet qui goutte")
    page = office.get(reverse("interventions:list")).content.decode()
    start = page.index('<td class="iv-cell">')
    card = page[start : page.index("</td>", start)]
    parts = [
        "Robinet qui goutte",
        "À planifier",
        f"Reçue le {timezone.localdate():%d.%m.%Y}",
        escape(item.location.building.street_line),
        f">{item.number}<",
        escape(item.requester.name),
    ]
    assert [card.index(part) for part in parts] == sorted(card.index(part) for part in parts)
    assert card.count("<a ") == 2  # l'objet, et la flèche pour la souris (hors tabulation)


def test_list_is_paginated_by_fifty(office, bureau):
    location = factories.location()
    requester = factories.requester()
    for _ in range(51):
        factories.intervention(bureau, requester_=requester, location_=location)
    first = office.get(reverse("interventions:list")).content.decode()
    second = office.get(reverse("interventions:list"), {"page": 2}).content.decode()
    assert first.count('class="number"') == 50
    assert second.count('class="number"') == 1


def test_history_of_a_logement_keeps_former_occupants_interventions(office, bureau):
    logement = factories.location(floor="2", designation="21")
    former, current = (
        factories.person(name="Ancien Occupant"),
        factories.person(name="Occupant Actuel"),
    )
    directory_services.record_occupant(
        location=logement, person=former, start_date=date(2024, 1, 1), actor=bureau
    )
    before = _aged(
        factories.intervention(
            bureau, location_=logement, onsite_contact=former, onsite_contact_role="occupant"
        ),
        300,
    )
    directory_services.record_occupant(
        location=logement, person=current, start_date=date(2026, 1, 1), actor=bureau
    )
    after = factories.intervention(bureau, location_=logement, priority="urgent")

    page = office.get(reverse("directory:location", args=[logement.pk])).content.decode()

    assert _order(page, [before, after]) == [after, before]  # la plus récente d'abord
    assert "Ancien Occupant" in page and "Occupant Actuel" in page
    assert "01.01.2024" in page and "01.01.2026" in page
    assert page.count('class="badge urgent"') == 2  # la carte et la rangée du bureau


def test_history_of_a_building_covers_all_its_places(office, bureau):
    building = factories.building()
    first = factories.intervention(bureau, location_=factories.location(building, designation="A"))
    common = factories.intervention(
        bureau,
        location_=factories.location(building, kind="partie_commune", floor="", designation="Cave"),
    )
    elsewhere = factories.intervention(bureau)

    page = office.get(reverse("directory:building", args=[building.pk])).content.decode()

    assert first.number in page and common.number in page
    assert elsewhere.number not in page
