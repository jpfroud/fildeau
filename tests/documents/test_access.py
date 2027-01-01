"""Droits sur les documents de la rubrique (lot F8 ; research.md R3, D-280, FR-011, FR-012).

Tests négatifs d'abord : jamais un document « Bureau seulement », à prix ou retiré chez un
intervenant ; seulement ses rattachements ; le droit se recalcule à chaque lecture.
"""

import pytest
from django.contrib.auth.models import AnonymousUser
from django.db import connection
from django.utils import timezone

from apps.documents.access import documents_visible_to
from apps.interventions import services
from apps.interventions.planning import Appointment
from apps.worksites import services as worksite_services
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db


def _visible(user) -> set:
    return set(documents_visible_to(user))


@pytest.fixture
def mine(bureau, technicien):
    """Intervention planifiée de l'intervenant, dans un logement d'un immeuble fictif."""
    return factories.planned(bureau, [technicien], make.today())


@pytest.fixture
def shown(bureau, mine):
    """Un document montré à l'équipe par rattachement possible."""
    location = mine.location
    return {
        "company": factories.document(bureau, team_visible=True),
        "intervention": factories.document(bureau, intervention=mine, team_visible=True),
        "location": factories.document(bureau, location=location, team_visible=True),
        "building": factories.document(bureau, building=location.building, team_visible=True),
    }


def test_the_office_sees_everything_that_is_not_removed(bureau, direction, mine, shown):
    hidden = factories.document(bureau, intervention=mine)
    prices = factories.document(bureau, has_prices=True)
    factories.document(bureau, team_visible=True, removed_at=timezone.now(), removed_by=bureau)
    expected = {*shown.values(), hidden, prices}
    assert _visible(bureau) == expected
    assert _visible(direction) == expected


def test_the_worker_sees_what_is_shown_on_his_places(technicien, shown):
    assert _visible(technicien) == set(shown.values())


def test_the_worker_never_sees_office_only_prices_or_removed(bureau, technicien, mine):
    location = mine.location
    for target in (
        {},
        {"intervention": mine},
        {"location": location},
        {"building": location.building},
    ):
        factories.document(bureau, **target)
        factories.document(bureau, has_prices=True, **target)
        factories.document(
            bureau, team_visible=True, removed_at=timezone.now(), removed_by=bureau, **target
        )
    assert _visible(technicien) == set()


def test_another_worker_sees_only_the_company_documents(technicien_b, shown):
    assert _visible(technicien_b) == {shown["company"]}


def test_places_without_his_intervention_stay_closed(bureau, technicien, mine):
    other_location = factories.location(mine.location.building, designation="B")
    other_building = factories.building()
    other_request = factories.intervention(bureau)
    factories.document(bureau, intervention=other_request, team_visible=True)
    factories.document(bureau, building=other_building, team_visible=True)
    factories.document(bureau, location=factories.location(other_building), team_visible=True)
    sibling = factories.document(bureau, location=other_location, team_visible=True)
    # Le logement voisin, dans son immeuble, n'est pas l'un de ses lieux.
    assert sibling not in _visible(technicien)
    assert _visible(technicien) == set()


def test_reassigned_intervention_shows_nothing_at_the_next_read(
    bureau, technicien, technicien_b, mine, shown
):
    services.plan_intervention(
        mine,
        appointment=Appointment.of(mine),
        workers=[technicien_b],
        version=mine.version,
        actor=bureau,
    )
    assert _visible(technicien) == {shown["company"]}
    assert _visible(technicien_b) == set(shown.values())


def test_an_intervention_without_a_date_shows_nothing(bureau, technicien):
    request_ = factories.intervention(bureau)
    services.plan_intervention(
        request_, appointment=Appointment(), workers=[technicien], version=1, actor=bureau
    )
    factories.document(bureau, intervention=request_, team_visible=True)
    factories.document(bureau, location=request_.location, team_visible=True)
    assert _visible(technicien) == set()


def test_a_cancelled_intervention_shows_nothing(bureau, technicien, mine, shown):
    factories.force_status(mine, "annulee")
    assert _visible(technicien) == {shown["company"]}


def test_disabled_accounts_and_accounts_without_field_work_see_nothing(
    make_user, technicien, shown
):
    technicien.is_active = False
    technicien.save(update_fields=["is_active"])
    assert _visible(technicien) == set()
    office_worker = make_user("tech.sans.terrain", role="technicien", is_field_worker=False)
    assert _visible(office_worker) == set()


def test_anonymous_sees_nothing(shown):
    assert _visible(AnonymousUser()) == set()


def test_a_visible_worksite_opens_its_building_and_its_places(bureau, technicien):
    """D-280 : l'immeuble d'un chantier qu'il voit, et les lieux de cet immeuble."""
    site = make.worksite(bureau, team=[technicien])
    on_building = factories.document(bureau, building=site.building, team_visible=True)
    place = factories.location(site.building)
    on_place = factories.document(bureau, location=place, team_visible=True)
    factories.document(bureau, building=site.building)
    assert _visible(technicien) == {on_building, on_place}
    # Un chantier annulé ne montre plus rien.
    worksite_services.cancel(site, actor=bureau)
    assert _visible(technicien) == set()


def test_the_rule_is_one_query(django_assert_num_queries, technicien, shown):
    with django_assert_num_queries(1):
        assert len(list(documents_visible_to(technicien))) == 4


def test_the_list_is_exactly_what_each_rule_gives(bureau, make_user):
    """Le filtre lu en listes (D-905) rend, pour chaque personne et chaque rattachement, les mêmes
    documents que les règles posées une à une ; un lieu ou un immeuble voisin n'ouvre rien."""
    people = [
        make_user(f"terrain.{rank}", role="technicien", first_name="Essai", last_name=f"N{rank}")
        for rank in range(3)
    ]
    jobs = [factories.planned(bureau, [person], make.today()) for person in people[:2]]
    site = make.worksite(bureau, team=[people[2]])
    buildings = [jobs[0].location.building, jobs[1].location.building, site.building]
    places = [jobs[0].location, jobs[1].location, factories.location(site.building)]
    neighbour = factories.location(buildings[0], designation="Voisin")
    targets = [{}, *({"intervention": job} for job in jobs)]
    targets += [{"building": building} for building in buildings]
    targets += [{"location": place} for place in (*places, neighbour)]
    found = {}
    for target in targets:
        key = next(iter(target.items()), ("company", None))
        found[key] = factories.document(bureau, team_visible=True, **target)
        factories.document(bureau, **target)  # bureau seulement
        factories.document(bureau, has_prices=True, **target)

    def expected(person, rank):
        keys = [("company", None), ("building", buildings[rank]), ("location", places[rank])]
        if rank < 2:
            keys.append(("intervention", jobs[rank]))
        return {found[key] for key in keys}

    for rank, person in enumerate(people):
        listed = list(documents_visible_to(person))
        assert len(listed) == len(set(listed))  # aucun document en double
        assert set(listed) == expected(person, rank)
    assert set(documents_visible_to(make_user("sans.rien", role="technicien"))) == {
        found["company", None]
    }


def test_queries_are_not_compiled():
    """``jit=off`` (D-905) : compiler ces filtres prenait plus de temps que les lire."""
    with connection.cursor() as cursor:
        cursor.execute("SHOW jit")
        assert cursor.fetchone() == ("off",)
