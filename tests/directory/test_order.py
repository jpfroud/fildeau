"""L'ordre des listes du Répertoire (constats R09-10 et R09-11, D-783).

« Personnes » suivait la civilité puis le prénom : trois « M. », toutes les « Mme », de nouveau des
« M. ». Les numéros d'une rue venaient dans l'ordre 10, 1, 26, 29, 30, 9, et changeaient d'une page
à l'autre. Données fictives.
"""

import re
from html import unescape

import pytest
from django.urls import reverse
from django.utils.html import strip_tags

from apps.directory import search, views
from apps.directory.models import Building, Person, Requester, RequesterKind
from apps.documents import places
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _shown(client, url: str) -> list[str]:
    page = client.get(url).content.decode()
    names = re.findall(r'<span class="row-card-title">(.*?)</span>', page, re.S)
    return [strip_tags(name) for name in names]


# Dans l'ordre attendu : le nom de famille, puis le prénom, sans la civilité ni les accents.
PEOPLE = [
    "Camille de Modèle",
    "M. et Mme Élan",
    "Zoé Élan (voisine)",
    "Mme Alex Exemple",
    "Immobilière Exemple SA",
    "Famille Modèle",
    "Mme Ada Modèle",
    "M. Kai Modèle",
    "M. Paul Modèle",
    "Mme Rita Modèle",
    "Mme Ada Modèle-Exemple",
    "Mlle Yael von der Modèle",
    "Mme Ada Zèbre",
]


def test_people_are_listed_by_family_name(office):
    for name in sorted(PEOPLE):
        factories.person(name)
    assert _shown(office, reverse("directory:index") + "?tout=personnes") == PEOPLE
    assert list(Person.objects.listed().values_list("name", flat=True)) == PEOPLE


def test_a_search_keeps_the_same_order(office):
    for name in sorted(PEOPLE):
        factories.person(name)
    found = [name for name in PEOPLE if "Mod" in name]
    assert _shown(office, reverse("directory:index") + "?q=mod") == found


def test_agencies_come_first_then_private_clients_by_family_name(office):
    kinds = {
        "Administration Exemple": RequesterKind.ADMINISTRATION,
        "Régie Modèle": RequesterKind.REGIE,
        "Régie Zèbre SA": RequesterKind.REGIE,
        "Mme Zoé Exemple": RequesterKind.PARTICULIER,
        "Immobilière Exemple SA": RequesterKind.PROPRIETAIRE,
        "M. Paul Modèle": RequesterKind.PROPRIETAIRE,
        "Mme Rita Modèle": RequesterKind.PARTICULIER,
    }
    for name, kind in reversed(kinds.items()):
        Requester.objects.create(name=name, kind=kind)
    assert _shown(office, reverse("directory:index") + "?tout=clients") == list(kinds)
    assert [client.name for client in search.requesters("mod")] == [
        "Régie Modèle",
        "M. Paul Modèle",
        "Mme Rita Modèle",
    ]


def test_the_letters_are_those_of_the_family_names(office, monkeypatch):
    """D-769 : au-delà de dix pages, une lettre ; « M » n'est plus celle de « M. » et de « Mme »."""
    monkeypatch.setattr(views, "BROWSE_PAGE", 2)
    monkeypatch.setattr(views, "LETTER_PAGES", 2)
    for name in ("M. Kai Modèle", "Mme Alex Exemple", "Mme Zoé Élan", "Mlle Ada de Zèbre", "(2)"):
        factories.person(name)
    page = office.get(reverse("directory:index") + "?tout=personnes").content.decode()
    assert re.findall(r"lettre=([\w-]+)", page) == ["0-9", "d", "e", "m"]
    shown = _shown(office, reverse("directory:index") + "?tout=personnes&lettre=e")
    assert shown == ["Mme Zoé Élan", "Mme Alex Exemple"]


NUMBERS = ["1", "9", "10", "12", "12 bis", "12-14", "12A", "26", "101"]


@pytest.fixture
def street():
    agency = factories.requester()
    concierge = factories.person("Concierge Modèle")
    # Une abréviation est la même rue ; un numéro tapé avec la rue garde sa place.
    rows = [("Rue du Courriel", number) for number in NUMBERS]
    rows[1] = ("Rue du Courriel 9", "")
    rows += [("Av. du Zèbre", "3"), ("Avenue du Zèbre", "20"), ("Place du Modèle", "")]
    for street, number in sorted(rows):
        building = factories.building(street=street, number=number)
        building.managing_agency, building.concierge = agency, concierge
        building.save()
    agency.lines = ["Av. du Zèbre 3", "Avenue du Zèbre 20", "Place du Modèle"]
    agency.lines += [f"Rue du Courriel {number}" for number in NUMBERS]
    return agency


def test_buildings_are_listed_by_street_then_number_everywhere(office, street):
    def lines(rows) -> list[str]:
        return [building.street_line for building in rows]

    assert lines(Building.objects.listed()) == street.lines
    shown = _shown(office, reverse("directory:index") + "?tout=immeubles")
    assert [name.split(",")[0] for name in shown] == street.lines
    courriel = street.lines[3:]
    assert lines(search.buildings("rue du courriel")) == courriel
    assert lines(places._buildings("courriel")) == courriel
    concierge = Person.objects.get()
    for name, pk in (("requester", street.pk), ("person", concierge.pk)):
        page = strip_tags(office.get(reverse(f"directory:{name}", args=[pk])).content.decode())
        spots = [page.index(f"{line}, 1000 Exempleville") for line in street.lines]
        assert spots == sorted(spots), name


def test_the_places_of_a_building_follow_their_numbers_too(office):
    building = factories.building()
    for floor, designation in (("10", "101"), ("2", "21"), ("2", "3"), ("1", "11")):
        factories.location(building, floor=floor, designation=designation)
    shown = [(place.floor, place.designation) for place in search.locations(building)]
    assert shown == [("1", "11"), ("2", "3"), ("2", "21"), ("10", "101")]


EXEMPLEVILLE = [
    ("Rue de l'Exemple", "1"),
    ("Rue de l'Exemple", "9"),
    ("Rue de l'Exemple", "12"),
    ("Petite Rue de l'Exemple", "3"),
    ("Ancienne Rue de la Gare", "7"),
    ("Rue de la Gare", "4"),
    ("Chemin de l'Exemple", "5"),
    ("Ruelle de l'Exemple", "2"),
    ("Avenue du Lac", "8"),
]


@pytest.fixture
def exempleville():
    """Une rue qui porte le nom de sa commune, comme beaucoup à Genève."""
    for name, number in sorted(EXEMPLEVILLE):
        factories.building(street=name, number=number)


def test_the_typed_street_comes_before_the_rest_of_its_town(office, exempleville):
    """R22-2 (D-795) : sur dix immeubles montrés, neuf étaient d'une autre rue d'Exempleville."""

    def found(rows) -> list[str]:
        return [building.street_line for building in rows]

    expected = [f"{name} {number}" for name, number in EXEMPLEVILLE[:6]]
    assert found(search.buildings("Rue de l'Exemple")) == expected
    assert found(places._buildings("Rue de l'Exemple")) == expected
    page = _shown(office, reverse("directory:index") + "?q=Rue+de+l%27Exemple")
    assert [unescape(name).split(",")[0] for name in page] == expected
    # Le numéro entier avant ceux qu'il commence ; la rue suffit, la commune peut suivre.
    assert found(search.buildings("rue de l'exemple 1"))[:2] == expected[::2][:2]
    assert found(search.buildings("Rue de l'Exemple, 1000 Exempleville"))[:3] == expected[:3]


def test_a_road_type_followed_by_a_word_is_a_whole_word(exempleville):
    """« Rue » ne trouve pas « Ruelle », « Ch. » ne trouve que le chemin ; seul, un type de voie
    n'est peut-être pas fini."""

    def found(typed) -> set[str]:
        return {building.street for building in search.buildings(typed)}

    assert found("Ch. de l'Exemple") == {"Chemin de l'Exemple"} == found("chemin exemple")
    assert found("av. lac") == {"Avenue du Lac"} == found("ave du lac")
    assert "Ruelle de l'Exemple" not in found("rue exemple")
    assert {"Ruelle de l'Exemple", "Rue de l'Exemple"} <= found("exemple rue")
    assert found("ruelle") == {"Ruelle de l'Exemple"}
