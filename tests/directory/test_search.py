"""Groupes « Immeubles », « Demandeurs » et « Personnes » de la recherche globale (lot F8, T014).

Mêmes fonctions que la page du répertoire, vers laquelle mène « Voir tout » : le nombre du
groupe est celui de la page, qui annonce désormais « Les 20 premiers sur N ». Données fictives.
"""

from datetime import date
from urllib.parse import urlencode

import pytest
from django.urls import reverse

from apps.core import search
from apps.directory.models import Occupancy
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


def test_people_with_their_current_place(bureau, django_assert_max_num_queries):
    current = factories.person("Noé Courant")
    factories.person("Noé Ailleurs")
    place = factories.location(factories.building(street="Rue des Essais", number="9"))
    Occupancy.objects.create(person=current, location=place, start_date=date(2026, 1, 1))
    with django_assert_max_num_queries(2):
        group = _group("personnes", bureau, "noe")
    assert group.total == 2
    hits = {hit.title: hit for hit in group.hits}
    assert hits["Noé Courant"].detail == str(place)
    assert hits["Noé Ailleurs"].detail == ""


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
