"""Groupes « Immeubles », « Demandeurs » et « Personnes » de la recherche globale (lot F8, T014).

Mêmes fonctions que la page du répertoire, vers laquelle mène « Voir tout » : le nombre du
groupe est celui de la page, qui annonce désormais « Les 20 premiers sur N ». Données fictives.
"""

from datetime import timedelta
from urllib.parse import urlencode

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core import search
from apps.directory.models import Building, Occupancy
from tests import factories

pytestmark = pytest.mark.django_db

INDEX = reverse("directory:index")


def _group(key, user, text):
    return dict(search.providers())[key].search(user, text)


def test_buildings_by_the_start_of_the_address(bureau):
    agency = factories.requester("Régie Fictive des Pins")
    building = factories.building(street="Avenue des Pins", number="12", managing_agency=agency)
    factories.building(street="Rue Basse", number="3")
    group = _group("immeubles", bureau, "av des pins")
    (hit,) = group.hits
    assert hit.title == str(building) and hit.detail == "Régie : Régie Fictive des Pins"
    assert hit.url == reverse("directory:building", args=[building.pk])
    assert group.more_url == f"{INDEX}?{urlencode({'q': 'av des pins'})}"


def test_requesters_without_accents(bureau):
    found = factories.requester("Gérance Hélvétia", kind="regie")
    (hit,) = _group("demandeurs", bureau, "helvetia").hits
    assert hit.title == "Gérance Hélvétia" and hit.detail == "Régie"
    assert hit.url == reverse("directory:requester", args=[found.pk])


def test_a_long_name_is_shown_whole_under_clients_and_agencies(bureau, login_client):
    """Liste t1 n° 16 (décision 23, N-G12) : le groupe « Clients et régies » ; un nom long n'est
    pas coupé à 100 signes, deux lignes au plus à l'écran."""
    name = "Régie " + " ".join(["Fictive"] * 16) + " Fin"
    factories.requester(name, kind="regie")
    page = login_client(bureau).get(reverse("search"), {"q": "fin"}).content.decode()
    assert "Clients et régies" in page and "Demandeurs" not in page
    assert f'<span class="row-card-title clamp-2">{name}</span>' in page
    assert len(name) > 100
    assert '<button type="submit" class="i-search"><span>Rechercher</span></button>' in page


def test_people_with_who_they_are(bureau, login_client, django_assert_num_queries):
    """R09-21, D-785 : sous un nom, ce qui dit qui c'est, sans ouvrir la fiche. Données fictives."""
    today = timezone.localdate()
    long_ago, left, soon = (today + timedelta(days=days) for days in (-900, -100, 9))
    homes = [
        factories.location(factories.building(street="Rue des Essais", number=str(number)))
        for number in range(11)
    ]

    def lives(name, *stays, watches=()):
        person = factories.person(name)
        for number, start, end in stays:
            Occupancy.objects.create(
                person=person, location=homes[number], start_date=start, end_date=end
            )
        for number in watches:
            Building.objects.filter(pk=homes[number].building_id).update(concierge=person)

    lives("Noé Courant", (1, long_ago, left), (2, left, None))
    lives("Noé Ancien", (3, long_ago, today))
    lives("Noé Futur", (4, soon, None))
    lives("Noé Ailleurs")
    lives("Noé Loge", (5, long_ago, left), watches=[6])
    lives("Noé Veilleur", (7, long_ago, None), watches=[8, 9, 10])
    with django_assert_num_queries(3):
        group = _group("personnes", bureau, "noe")
    expected = {
        "Noé Courant": str(homes[2]),
        "Noé Ancien": f"Ancien occupant de {homes[3]}",
        "Noé Futur": f"À partir du {soon:%d.%m.%Y} : {homes[4]}",
        "Noé Ailleurs": "",
        "Noé Loge": "Concierge de Rue des Essais 6",
        "Noé Veilleur": f"{homes[7]} · Concierge de Rue des Essais 8, Rue des Essais 9"
        " et 1 de plus",
    }
    assert {hit.title: hit.detail for hit in group.hits} == expected
    # La page du répertoire dit la même chose, cherchée ou parcourue.
    for query in ("?q=noe", "?tout=personnes", ""):
        page = login_client(bureau).get(INDEX + query).content.decode()
        for roles in filter(None, expected.values()):
            for role in roles.split(" · "):
                assert f'<span class="hint">{role}</span>' in page, (query, role)


@pytest.mark.parametrize("key", ["immeubles", "demandeurs"])
def test_one_query_per_group(bureau, key, django_assert_num_queries):
    factories.building(street="Rue Fictive")
    factories.requester("Fictive Gérances")
    with django_assert_num_queries(1):
        _group(key, bureau, "fictive")


def test_counts_agree_with_the_directory_page(login_client, bureau):
    for index in range(25):
        factories.requester(f"Régie Témoin {index}")
    group = _group("demandeurs", bureau, "temoin")
    assert group.total == 25 and len(group.hits) == search.SHOWN
    page = login_client(bureau).get(INDEX, {"q": "temoin"}).content.decode()
    assert "Les 20 premiers sur 25 : précisez la recherche." in page


def test_the_page_says_nothing_when_everything_is_shown(login_client, bureau):
    factories.requester("Régie Témoin")
    page = login_client(bureau).get(INDEX, {"q": "temoin"}).content.decode()
    assert "premiers sur" not in page


def test_nothing_found_gives_no_group(bureau):
    for key in ("immeubles", "demandeurs", "personnes"):
        assert _group(key, bureau, "introuvable") is None, key


def test_the_technician_gets_no_group(technicien):
    factories.requester("Régie Témoin")
    assert _group("demandeurs", technicien, "temoin") is None
