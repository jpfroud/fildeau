"""Chercher un numéro de téléphone (constat R09-8, D-781).

Le téléphone sonne, l'écran montre un numéro : tapé tel quel, il trouve la personne, la régie et
leurs interventions, et l'entreprise sous-traitante, qu'il soit enregistré « 078 000 12 34 »,
« +41 78 000 12 34 » ou « 0041 78 000 12 34 », avec ou sans espaces. Numéros fictifs.
"""

import datetime

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core import search
from apps.directory import normalize
from apps.directory.models import Occupancy
from apps.interventions.models import Intervention
from tests import factories

pytestmark = pytest.mark.django_db

INDEX = reverse("directory:index")
TRACKING = reverse("billing:tracking")
TO_PLAN = reverse("interventions:list")
STORED = [
    "078 000 12 34",
    "0780001234",
    "+41 78 000 12 34",
    "+41780001234",
    "0041 78 000 12 34",
    "+41 (0)78 000 12 34",
    "078/000.12.34 (le soir)",
]
TYPED = [
    "078 000 12 34",
    "0780001234",
    "078.000.12.34",
    "078\u00a0000\u202f12\u00a034",
    "+41 78 000 12 34",
    "+41 (0)78 000 12 34",
    "0041 78 000 12 34",
    "0041780001234",
    "41 78 000 12 34",
    "78 000 12 34",
    "078 000 12",  # pas encore entier
    "078 000",  # six chiffres
    "+41 78 000",
    "0041 78 000 12 3",
    "000 12 34",  # la fin seulement
]


def _hits(key, user, text) -> list[str]:
    group = dict(search.providers())[key].search(user, text)
    return [hit.title for hit in group.hits] if group else []


@pytest.mark.parametrize("stored", STORED)
def test_every_way_of_writing_finds_the_person(bureau, stored):
    factories.person("Mme Camille Modèle", phone=stored)
    factories.person("Un Autre", phone="079 111 22 33")
    for typed in TYPED:
        assert _hits("personnes", bureau, typed) == ["Mme Camille Modèle"], typed


@pytest.mark.parametrize("stored", ["06 00 00 12 34", "+33 6 00 00 12 34", "0033600001234"])
@pytest.mark.parametrize("typed", ["06 00 00 12 34", "+33 6 00 00 12 34", "0033 600001234"])
def test_a_number_of_a_neighbouring_country(bureau, stored, typed):
    factories.person("Mme Camille Modèle", phone=stored)
    assert _hits("personnes", bureau, typed) == ["Mme Camille Modèle"]


@pytest.mark.parametrize(
    "typed",
    [
        "078 00",  # cinq chiffres : un NPA et un numéro de rue en ont autant
        "0041 78",  # l'indicatif et le réseau : ce serait la moitié du répertoire
        "+41 78 00",
        "079 000 12 34",
        "078 000 12 35",
        "078 000 12 34 bis",
        "tel 078 000 12 34",
        "²78000",
        "+",
    ],
)
def test_what_is_not_this_number_finds_nobody(bureau, typed):
    factories.person("Mme Camille Modèle", phone="078 000 12 34")
    assert _hits("personnes", bureau, typed) == []


def test_a_word_is_never_read_as_a_number():
    for typed in ("", None, "Modèle", "Modèle 078 000 12 34", "12 345", "+41"):
        assert normalize.phone_parts(typed) == [], typed


def test_the_directory_finds_people_agencies_and_companies(login_client, bureau, direction):
    factories.person("Mme Camille Modèle", phone="+41 78 000 12 34")
    factories.requester("Régie Fictive des Pins", phone="0780001234")
    factories.company(direction, name="Sanitaire Exemple SA", phone="078 000 12 34")
    page = login_client(bureau).get(INDEX, {"q": "0041 78 000 12 34"}).content.decode()
    for name in ("Mme Camille Modèle", "Régie Fictive des Pins", "Sanitaire Exemple SA"):
        assert name in page
    # Le numéro trouvé s'écrit sous chaque nom, tel qu'il est enregistré.
    for phone in ("+41 78 000 12 34", "0780001234", "078 000 12 34"):
        assert f"{phone}</span>" in page
    assert "Rien trouvé parmi : immeubles." in page


def test_the_global_search_finds_the_company_too(login_client, bureau, direction):
    company = factories.company(direction, name="Sanitaire Exemple SA", phone="022 000 00 99")
    other = factories.company(direction, name="Peinture Exemple Sàrl", trade="Peinture")
    factories.subcontractor(other, phone="078 000 12 34")
    page = login_client(bureau).get(reverse("search"), {"q": "+41 22 000 00 99"}).content.decode()
    assert "Entreprises sous-traitantes" in page and "Sanitaire Exemple SA" in page
    assert reverse("directory:company", args=[company.pk]) in page
    # Le portable d'un sous-traitant mène à son entreprise, dont la fiche le montre.
    assert _hits("entreprises", bureau, "078 000 12 34") == ["Peinture Exemple Sàrl"]
    assert _hits("entreprises", bureau, "peinture") == ["Peinture Exemple Sàrl"]


def test_the_number_finds_the_interventions(bureau):
    """Le contact sur place, le demandeur, l'occupant du logement ce jour-là (D-794), même parti
    depuis ; pas l'occupant qui doit encore arriver (D-777)."""
    contact = factories.person("Mme Camille Modèle", phone="+41 78 000 12 34")
    agency = factories.requester("Régie Fictive des Pins", phone="0780001234")
    home, former, awaited = (factories.location() for _ in range(3))
    today = datetime.date.today()
    past, later = today - datetime.timedelta(days=400), today + datetime.timedelta(days=60)
    Occupancy.objects.create(person=contact, location=home, start_date=past)
    Occupancy.objects.create(person=contact, location=former, start_date=past, end_date=today)
    Occupancy.objects.create(person=contact, location=awaited, start_date=later)
    found = [
        factories.intervention(bureau, onsite_contact=contact, subject="Son nom"),
        factories.intervention(bureau, agency, subject="Sa régie"),
        factories.intervention(bureau, location_=home, subject="Son logement"),
        factories.intervention(bureau, location_=former, subject="Son ancien logement"),
    ]
    long_ago = timezone.now() - datetime.timedelta(days=200)
    Intervention.objects.filter(pk=found[-1].pk).update(created_at=long_ago, status="terminee")
    factories.intervention(bureau, location_=former, subject="Chez son successeur")
    factories.intervention(bureau, location_=awaited, subject="Son futur logement")
    factories.intervention(bureau, subject="Un autre")
    numbers = sorted(intervention.number for intervention in found)
    titles = _hits("interventions", bureau, "078 000 12 34")
    assert sorted(title.split(" · ")[0] for title in titles) == numbers


def test_the_lists_of_interventions_take_a_number(login_client, bureau):
    agency = factories.requester("Régie Fictive des Pins", phone="022 000 00 99")
    wanted = factories.intervention(bureau, agency, subject="Fuite sous l'évier")
    other = factories.intervention(bureau, subject="Autre travail")
    client = login_client(bureau)
    for url in (TO_PLAN, TRACKING):
        page = client.get(url, {"q": "+41 22 000 00 99"}).content.decode()
        assert wanted.number in page and other.number not in page, url
    assert "téléphone" in client.get(TRACKING).content.decode()


def test_the_number_of_an_intervention_still_finds_it(bureau):
    intervention = factories.intervention(bureau)
    (title,) = _hits("interventions", bureau, intervention.number)
    assert title.startswith(intervention.number)


@pytest.mark.parametrize("role", ["technicien", "sous_traitant"])
def test_nobody_outside_the_office_searches_a_number(
    login_client, bureau, direction, technicien, role
):
    """Un numéro dirait à qui il est : la recherche est au bureau, et rien ne répond aux autres."""
    worker = technicien
    if role == "sous_traitant":
        worker = factories.subcontractor(factories.company(direction))
    person = factories.person("Mme Camille Modèle", phone="078 000 12 34")
    agency = factories.requester("Régie Fictive des Pins", phone="078 000 12 34")
    factories.intervention(bureau, agency, onsite_contact=person)
    client = login_client(worker)
    for url in (INDEX, TRACKING, TO_PLAN, reverse("search")):
        response = client.get(url, {"q": "078 000 12 34"})
        assert response.status_code == 403, url
        assert b"Camille" not in response.content and b"Pins" not in response.content
    for key in ("personnes", "demandeurs", "entreprises", "interventions"):
        assert _hits(key, worker, "078 000 12 34") == [], key


@pytest.mark.parametrize("key", ["personnes", "demandeurs", "entreprises", "interventions"])
def test_a_number_costs_no_more_reads_than_a_name(
    bureau, direction, key, django_assert_max_num_queries
):
    for index in range(4):
        person = factories.person(f"Personne {index}", phone="078 000 12 34")
        agency = factories.requester(f"Régie {index}", phone="078 000 12 34")
        factories.company(direction, name=f"Entreprise {index}", phone="078 000 12 34")
        factories.intervention(bureau, agency, onsite_contact=person)
    # Une personne : qui elle est, en une lecture de plus (R09-21), par le nom aussi.
    reads = 3 if key == "personnes" else 2
    names = {"entreprises": "Entreprise", "demandeurs": "Régie"}
    for text in (names.get(key, "Personne"), "078 000 12 34"):
        with django_assert_max_num_queries(reads):
            assert len(_hits(key, bureau, text)) == 4
