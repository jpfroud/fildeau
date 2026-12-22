"""Fiches du répertoire (lot L5, D-490) : la fiche d'un demandeur montre ses interventions, celle
d'un immeuble ses chantiers.

Le répertoire n'importe ni les interventions ni les chantiers : chaque app inscrit son bloc
(``apps.directory.history``). Le répertoire est au bureau (403 au terrain). Le bloc d'un
demandeur : les plus récentes d'abord, 25 au plus, avec leur nombre et le lien du suivi ; celui
d'un immeuble : tous ses chantiers, annulés compris, avec leur état et leurs dates, jamais un
prix. Données fictives, horloge figée.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.directory import history
from apps.interventions import history as intervention_history
from apps.interventions.models import Intervention
from apps.worksites import services as worksite_services
from apps.worksites.models import Worksite
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

MOMENT = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: MOMENT)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


def _site(actor, name, building):
    site = make.worksite(actor, name=name)
    Worksite.objects.filter(pk=site.pk).update(building=building)
    site.refresh_from_db()
    return site


def _requester_page(client, requester) -> str:
    return client.get(reverse("directory:requester", args=[requester.pk])).content.decode()


def _building_page(client, building) -> str:
    return client.get(reverse("directory:building", args=[building.pk])).content.decode()


def test_the_requester_sheet_lists_its_interventions_newest_first(office, bureau):
    regie = factories.requester(name="Exemple Gérance SA")
    older = factories.intervention(bureau, requester_=regie, subject="Fuite fictive au 2e")
    newer = factories.intervention(bureau, requester_=regie, subject="Robinet fictif qui goutte")
    Intervention.objects.filter(pk=older.pk).update(created_at=MOMENT - timedelta(days=3))
    other = factories.intervention(bureau, requester_=factories.requester(name="Sacha Exemple"))
    page = _requester_page(office, regie)
    block = page[page.index('id="requester-interventions-title"') :]
    assert "Interventions (2)" in block
    assert block.index(newer.number) < block.index(older.number)
    assert "Robinet fictif qui goutte" in block and "Fuite fictive au 2e" in block
    assert other.number not in page
    assert reverse("interventions:detail", args=[newer.number]) in block


def test_a_requester_without_intervention_says_so(office):
    page = _requester_page(office, factories.requester(name="Exemple Gérance SA"))
    assert "Aucune intervention pour ce demandeur." in page


def test_only_the_latest_are_listed_with_the_count_and_the_tracking_link(
    office, bureau, monkeypatch
):
    monkeypatch.setattr(intervention_history, "LATEST", 2)
    regie = factories.requester(name="Exemple Gérance SA")
    made = [factories.intervention(bureau, requester_=regie) for _ in range(3)]
    for days, item in enumerate(reversed(made)):
        Intervention.objects.filter(pk=item.pk).update(created_at=MOMENT - timedelta(days=days))
    page = _requester_page(office, regie)
    block = page[page.index('id="requester-interventions-title"') :]
    assert "Interventions (3)" in block and "Les 2 plus récentes." in block
    assert made[0].number not in block
    assert (
        reverse("billing:tracking") + "?etat=toutes&amp;demandeur=Exemple+G%C3%A9rance+SA" in block
    )


def test_the_building_sheet_lists_its_worksites_with_their_state(office, bureau):
    building = factories.building(street="Chemin des Essais", number="8")
    running = _site(bureau, "Villa des Essais", building)
    make.step(running, bureau, start=date(2026, 12, 14), end=date(2026, 12, 18))
    cancelled = _site(bureau, "Villa Annulée", building)
    worksite_services.cancel(cancelled, actor=bureau)
    elsewhere = make.worksite(bureau, name="Villa Ailleurs")
    page = _building_page(office, building)
    block = page[page.index('id="building-worksites-title"') :]
    assert "Chantiers (2)" in block
    assert running.number in block and cancelled.number in block
    assert reverse("worksites:detail", args=[running.number]) in block
    assert "En cours" in block and "Annulé" in block
    assert elsewhere.number not in page
    assert "CHF" not in block and "763" not in block


def test_a_building_without_worksite_says_so(office):
    assert "Aucun chantier dans cet immeuble." in _building_page(office, factories.building())


def test_a_place_sheet_has_no_worksite_block(office):
    location = factories.location()
    page = office.get(reverse("directory:location", args=[location.pk])).content.decode()
    assert 'id="building-worksites-title"' not in page


def test_the_field_never_opens_the_directory(field, bureau):
    regie = factories.requester(name="Exemple Gérance SA")
    building = factories.building()
    assert field.get(reverse("directory:requester", args=[regie.pk])).status_code == 403
    assert field.get(reverse("directory:building", args=[building.pk])).status_code == 403


def test_the_blocks_come_from_the_apps_above():
    """Le répertoire ne connaît que son registre : les blocs viennent de leurs apps."""
    assert intervention_history.requester_history in history._requester_providers
    assert any(provider.__module__ == "apps.worksites.places" for provider in history._providers)
    assert any(
        provider.__module__ == "apps.worksites.places" for provider in history._requester_providers
    )
