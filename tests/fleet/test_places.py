"""Lieux du jour de la carte (lot F12, spec 019, US1, FR-002 à FR-007, research.md R6). Un lundi
fixe ; données fictives seulement."""

from datetime import UTC, date, datetime, time, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.fleet import places
from apps.interventions.models import Status
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
TUESDAY = MONDAY + timedelta(days=1)


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    # 9 h à Zurich, un lundi.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


@pytest.fixture
def site(bureau, technicien, technicien_b):
    return make.worksite(bureau, name="Villa des Essais", team=[technicien, technicien_b])


def test_one_place_per_intervention_with_its_workers(bureau, technicien, technicien_b):
    planned = factories.planned(
        bureau, [technicien, technicien_b], MONDAY, "matin", subject="Fuite fictive"
    )
    [place] = places.today(MONDAY)
    assert place.id == f"lieu-i-{planned.number}"
    assert place.building == planned.location.building
    assert place.address == str(planned.location.building)
    assert place.key == planned.location.building.normalized_key
    assert (place.when, place.title, place.state) == ("Matin", "Fuite fictive", "Planifiée")
    assert place.tone == ""  # bleu ciel, comme la pastille « Planifiée » des listes
    assert place.workers == ("Lou L.", "Tom T.")
    assert place.url == reverse("interventions:detail", args=[planned.number])


def test_a_step_is_one_place_with_the_shown_workers_of_its_team(
    bureau, technicien, technicien_b, site
):
    step = make.step(site, bureau, label="Pose", start=MONDAY, team=[technicien, technicien_b])
    [place] = places.today(MONDAY)
    assert place.id == f"lieu-s-{step.pk}"
    assert place.building == site.building
    assert (place.when, place.title, place.state) == (
        "Journée",
        "Chantier Villa des Essais – Pose",
        "En cours",
    )
    assert place.tone == "status--live"
    assert place.workers == ("Lou L.", "Tom T.")
    assert place.url == reverse("worksites:detail", args=[site.number])
    make.finish(step, technicien)
    [place] = places.today(MONDAY)
    assert (place.state, place.tone) == ("Terminée", "status--ok")


def test_places_follow_the_hours_with_the_steps_first(bureau, technicien, technicien_b, site):
    afternoon = factories.planned(bureau, [technicien], MONDAY, "apres_midi")
    timed = factories.planned(
        bureau, [technicien_b], MONDAY, "heure", start_time=time(7, 30), end_time=time(9)
    )
    morning = factories.planned(bureau, [technicien_b], MONDAY, "matin")
    whole = factories.planned(bureau, [technicien], MONDAY, "journee")
    step = make.step(site, bureau, label="Pose", start=MONDAY, team=[technicien])
    found = places.today(MONDAY)
    assert [place.id for place in found] == [
        f"lieu-s-{step.pk}",
        f"lieu-i-{morning.number}",
        f"lieu-i-{whole.number}",
        f"lieu-i-{timed.number}",
        f"lieu-i-{afternoon.number}",
    ]
    assert [place.when for place in found] == [
        "Journée",
        "Matin",
        "Journée",
        "07:30–09:00",
        "Après-midi",
    ]


def test_only_what_the_planning_shows_that_day(bureau, technicien, site):
    """Test indépendant de l'US1 : deux interventions aujourd'hui à deux adresses suisses, une en
    France voisine et une étape de chantier font quatre lieux ; ni celle de demain ni l'annulée."""
    swiss = [factories.planned(bureau, [technicien], MONDAY, "matin") for _ in range(2)]
    french = factories.planned(
        bureau,
        [technicien],
        MONDAY,
        "apres_midi",
        location_=factories.location(factories.building(postal_code="74100", city="Exempleville")),
    )
    make.step(site, bureau, label="Pose", start=MONDAY, team=[technicien])
    factories.planned(bureau, [technicien], TUESDAY, "matin")
    gone = factories.planned(bureau, [technicien], MONDAY, "matin")
    factories.force_status(gone, Status.ANNULEE)
    found = places.today(MONDAY)
    assert len(found) == 4
    assert {place.id for place in found} >= {f"lieu-i-{i.number}" for i in (*swiss, french)}
    assert sum(place.building.postal_code == "74100" for place in found) == 1


def test_the_reads_do_not_grow_with_the_places(bureau, technicien, technicien_b, site):
    factories.planned(bureau, [technicien], MONDAY, "matin")
    make.step(site, bureau, label="Pose", start=MONDAY, team=[technicien])
    places.today(MONDAY)  # l'équipe se lit une seule fois par page (D-768)
    with CaptureQueriesContext(connection) as few:
        assert len(places.today(MONDAY)) == 2
    for _ in range(4):
        factories.planned(bureau, [technicien, technicien_b], MONDAY, "apres_midi")
    other = make.worksite(bureau, name="Atelier des Essais", team=[technicien_b])
    for label in ("Dépose", "Pose", "Finitions"):
        make.step(other, bureau, label=label, start=MONDAY, team=[technicien_b])
    with CaptureQueriesContext(connection) as many:
        assert len(places.today(MONDAY)) == 9
    assert len(many) == len(few)


def test_a_day_without_place_reads_only_the_planning(bureau, django_assert_num_queries):
    with django_assert_num_queries(2):  # affectations, étapes du fournisseur
        assert places.today(MONDAY) == []
