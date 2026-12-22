"""Fiches du répertoire (lot L5, D-490) : la fiche d'un demandeur montre ses interventions, celle
d'un immeuble ses chantiers.

Le répertoire n'importe ni les interventions ni les chantiers : chaque app inscrit son bloc
(``apps.directory.history``). Le répertoire est au bureau (403 au terrain). Le bloc d'un
demandeur, comme l'historique des demandes d'un immeuble ou d'un lieu (I-4) : les plus récentes
d'abord, 20 au plus, dans les rangées de la liste des demandes, avec leur nombre et « Voir
toutes » vers le suivi filtré ; celui d'un immeuble : tous ses chantiers, annulés compris, avec
leur état et leurs dates, jamais un prix. Données fictives, horloge figée.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.directory import history
from apps.interventions import history as intervention_history
from apps.interventions.appointments import AppointmentSlot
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


def _place_page(client, location) -> str:
    return client.get(reverse("directory:location", args=[location.pk])).content.decode()


def _history(page: str) -> str:
    start = page.index('id="history-title"')
    return page[start : page.index("</section>", start)]


def _received(made):
    """Le premier reçu il y a le plus de jours, le dernier aujourd'hui."""
    for days, item in enumerate(reversed(made)):
        Intervention.objects.filter(pk=item.pk).update(created_at=MOMENT - timedelta(days=days))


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
    url = reverse("billing:tracking") + "?etat=toutes&amp;demandeur=Exemple+G%C3%A9rance+SA"
    assert f'<a class="see-all" href="{url}">Voir toutes<span class="visually-hidden">' in block


def test_a_building_sheet_shows_its_latest_requests_then_all_of_them(office, bureau, monkeypatch):
    """I-4 (Safari d'iPhone) : la fiche montrait toutes les demandes dans un tableau (36 000 px,
    numéros coupés) ; les plus récentes dans les rangées des listes, leur nombre, puis « Voir
    toutes » vers le suivi filtré exactement sur cet immeuble."""
    monkeypatch.setattr(intervention_history, "LATEST", 2)
    building = factories.building(street="Chemin des Essais", number="8")
    cellar = factories.location(building, kind="partie_commune", floor="", designation="Cave")
    made = [
        factories.intervention(bureau, location_=cellar, subject=f"Fuite fictive {n}")
        for n in range(3)
    ]
    _received(made)
    block = _history(_building_page(office, building))
    assert "Interventions (3)" in block and "Les 2 plus récentes." in block
    assert block.index(made[2].number) < block.index(made[1].number)
    assert made[0].number not in block
    assert '<table class="row-table">' in block and '<th scope="col">Lieu</th>' in block
    assert "Partie commune : Cave" in block and "Reçue le 15.12.2026" in block
    # Une demande planifiée dit la date de son rendez-vous (R-59, D-539).
    day = date(2026, 12, 18)
    Intervention.objects.filter(pk=made[2].pk).update(
        appointment_start_date=day,
        appointment_end_date=day,
        appointment_slot=AppointmentSlot.JOURNEE,
    )
    assert "Rendez-vous le 18.12.2026" in _history(_building_page(office, building))
    url = f"{reverse('billing:tracking')}?etat=toutes&amp;immeuble={building.pk}"
    assert (
        f'<a class="see-all" href="{url}">Voir toutes<span class="visually-hidden"> les 3 '
        "interventions de cet immeuble</span></a>"
    ) in block


def test_a_place_sheet_links_to_its_own_requests(office, bureau, monkeypatch):
    monkeypatch.setattr(intervention_history, "LATEST", 1)
    location = factories.location(designation="21")
    _received([factories.intervention(bureau, location_=location) for _ in range(2)])
    block = _history(_place_page(office, location))
    assert "Interventions (2)" in block
    assert '<th scope="col">Lieu</th>' not in block
    assert f"?etat=toutes&amp;lieu={location.pk}" in block and "de ce lieu" in block


def test_a_short_history_shows_everything_without_link(office, bureau):
    location = factories.location()
    factories.intervention(bureau, location_=location)
    block = _history(_place_page(office, location))
    assert "Interventions (1)" in block
    assert "Voir toutes" not in block and "plus récentes" not in block
    empty = _history(_place_page(office, factories.location()))
    assert "Interventions (0)" in empty and "Aucune intervention pour ce lieu." in empty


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


def test_the_long_history_comes_after_the_other_blocks(office, bureau):
    """A-G3, point 4 de f4 dans « décidé contre fait » : au téléphone, « Entretiens »,
    « Documents » et « Chantiers » venaient après les vingt cartes d'interventions ; l'historique
    passe maintenant après les autres blocs, sur la fiche d'un lieu comme d'un immeuble."""
    location = factories.location()
    factories.intervention(bureau, location_=location)
    factories.maintenance_rule(bureau, location)
    factories.document(bureau, location=location)
    factories.document(bureau, name="plan-fictif.pdf", building=location.building)
    page = office.get(reverse("directory:location", args=[location.pk])).content.decode()
    history_at = page.index('id="history-title"')
    assert page.index('id="entretiens-lieu"') < history_at
    assert page.index('id="doc-box-title"') < history_at
    page = _building_page(office, location.building)
    history_at = page.index('id="history-title"')
    assert page.index('id="building-worksites-title"') < history_at
    assert page.index('id="doc-box-title"') < history_at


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
