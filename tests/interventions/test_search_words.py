"""Un nom et une rue ensemble (recette du 22.12.2026, R22-3, D-793).

Au téléphone, on entend « Truelle, avenue des Démos 12 » : chaque mot tapé peut être dans un autre
champ de la même intervention. La recherche générale, « Suivi » et « Rattaché à » des documents
disent la même chose. Noms, rues et numéros inventés.
"""

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.documents import places
from apps.interventions import tracking as lists
from apps.interventions.access import interventions_visible_to
from apps.interventions.models import Intervention
from tests import factories

from .searches import group, tracking

pytestmark = pytest.mark.django_db

OFFICE_PAGES = [
    reverse("search"),
    reverse("billing:tracking"),
    reverse("exports:list_csv"),
    reverse("documents:suggest"),
]


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def wanted(bureau):
    """Le travail d'Agathe Truelle à l'avenue des Démos 12 ; elle a appelé d'ailleurs aussi, et
    d'autres habitent là."""
    demos = factories.building(street="Avenue des Démos", number="12")
    agathe = factories.person("Agathe Truelle")
    wanted = factories.intervention(
        bureau,
        requester_=factories.requester("Régie Modèle"),
        location_=factories.location(demos),
        onsite_contact=agathe,
        subject="Robinet qui goutte",
        work_order_ref="BT-4242",
    )
    factories.intervention(bureau, onsite_contact=agathe, subject="Ailleurs")
    factories.intervention(bureau, location_=factories.location(demos, designation="B"))
    return wanted


@pytest.mark.parametrize(
    "typed",
    [
        "Truelle avenue des Démos 12",
        "avenue des Démos 12 Truelle",
        "Truelle Démos",
        "demos truelle",
        "chez Mme Truelle, à l'av. des Démos 12",
        "Agathe robinet",
        "Modèle Démos goutte",
        "BT-4242 Truelle",
        "{number} Truelle",
    ],
)
def test_each_word_may_be_anywhere_in_the_same_intervention(office, bureau, wanted, typed):
    text = typed.format(number=wanted.number)
    assert group(bureau, text) == [wanted.number]
    assert tracking(office, text) == [wanted.number]
    # « Rattaché à » des documents (D-692) : la même règle.
    [job] = [item for item in places.suggestions(bureau, text).items if item.icon == "i-wrench"]
    assert job.key == f"intervention-{wanted.pk}"


def test_every_word_still_counts(office, bureau, wanted):
    for typed in ("Truelle introuvable", "Truelle Démos 14", "Démos 12 Basile"):
        assert group(bureau, typed) == [] == tracking(office, typed), typed


def test_a_house_number_is_never_the_start_of_a_postal_code(office, bureau):
    """D-740 : à Genève, tout NPA commence par 12."""
    street = {"street": "Avenue des Démos", "postal_code": "1200"}
    there = factories.location(factories.building(number="12", **street))
    here = factories.intervention(bureau, location_=there)
    factories.intervention(
        bureau, location_=factories.location(factories.building(number="7", **street))
    )
    assert group(bureau, "avenue des Démos 12") == [here.number]
    assert tracking(office, "", adresse="avenue des Démos 12") == [here.number]
    assert len(tracking(office, "Démos 1200")) == 2


def test_small_words_alone_are_still_searched(bureau):
    found = factories.intervention(bureau, subject="Le chauffe-eau")
    assert group(bureau, "le") == [found.number]


# Les droits --------------------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["technicien", "sous_traitant"])
@pytest.mark.parametrize("typed", ["Truelle avenue des Démos 12", "Truelle", "avenue des Démos"])
def test_nobody_outside_the_office_searches(
    login_client, bureau, direction, technicien, wanted, role, typed
):
    worker = technicien
    if role == "sous_traitant":
        worker = factories.subcontractor(factories.company(direction))
    client = login_client(worker)
    for url in OFFICE_PAGES:
        response = client.get(url, {"q": typed, "recherche": typed, "etat": "toutes"})
        assert response.status_code == 403 and wanted.number.encode() not in response.content, url
    assert group(worker, typed) == [] and places.suggestions(worker, typed).items == ()
    assert group(bureau, typed)


def test_a_worker_never_finds_more_than_his_own(bureau, technicien, technicien_b, wanted):
    """Même prévue chez lui, la carte du groupe dit l'état de la facturation : rien au terrain. Lue
    par le code, la recherche d'un ouvrier ne sort pas de ses interventions."""
    factories.planned(bureau, [technicien], timezone.localdate(), intervention_=wanted)
    factories.force_status(wanted, "facturee")
    assert group(technicien, "Truelle") == [] == group(technicien, factories.INVOICE_REF)

    def found(worker, typed) -> list[str]:
        rows, _ = lists.searched(interventions_visible_to(worker), {"q": typed})
        return [row.number for row in rows]

    assert found(technicien, "Truelle") == [wanted.number]  # pas celle d'ailleurs
    assert found(technicien, "Démos") == [wanted.number]  # ni celle du logement voisin
    assert found(technicien_b, "Truelle Démos") == []


# Le coût ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("typed", ["truelle", "truelle avenue des demos 12 robinet"])
def test_more_words_cost_no_more_reads(bureau, wanted, typed, django_assert_num_queries):
    with django_assert_num_queries(2):
        assert group(bureau, typed)


def test_the_shared_lists_find_the_same(office, bureau, wanted):
    """« À planifier » et les autres listes prennent la même règle (``tracking.searched``)."""
    page = office.get(reverse("interventions:list"), {"q": "Truelle Démos"}).content.decode()
    assert wanted.number in page and "Ailleurs" not in page
    found, _ = lists.searched(Intervention.objects.all(), {"q": "Truelle Démos"})
    assert [item.number for item in found] == [wanted.number]
