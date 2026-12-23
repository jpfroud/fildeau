"""Une rue et une commune du même nom : la rue tapée d'abord (recette du 22.12.2026, R22-2,
D-795). À Genève, c'est le cas de toute rue qui porte le nom d'une commune. Adresses inventées.
"""

import re
from datetime import date

import pytest
from django.urls import reverse

from apps.interventions.models import Intervention
from tests import factories

from .searches import SUIVI, done, group, lives, tracking

pytestmark = pytest.mark.django_db

EXPORT = reverse("exports:list_csv")


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def town(bureau):
    """La rue de l'Exemple, et d'autres rues d'Exempleville ; le plus récent est ailleurs."""
    days = {
        "Rue de l'Exemple 1": date(2019, 5, 6),
        "Rue de l'Exemple 12": date(2021, 5, 6),
        "Petite Rue de l'Exemple 2": date(2022, 5, 6),
        "Rue de la Gare 4": date(2026, 12, 1),
        "Ruelle de l'Exemple 3": date(2026, 12, 2),
        "Chemin de l'Exemple 5": date(2026, 12, 3),
        "Avenue du Lac 8": date(2026, 12, 4),
    }
    jobs = {}
    for address, day in days.items():
        street, _, number = address.rpartition(" ")
        place = factories.location(factories.building(street=street, number=number))
        jobs[address] = done(bureau, place, day, subject="Fuite").number
    return jobs


def _streets(town, numbers) -> list[str]:
    named = {number: address for address, number in town.items()}
    return [named[number] for number in numbers]


def test_the_typed_street_comes_before_its_town(office, bureau, town):
    expected = [
        "Rue de l'Exemple 12",
        "Rue de l'Exemple 1",
        "Petite Rue de l'Exemple 2",
        "Rue de la Gare 4",
    ]
    typed = "Rue de l'Exemple"
    assert _streets(town, group(bureau, typed)) == expected
    assert _streets(town, tracking(office, typed)) == expected
    assert _streets(town, tracking(office, "", adresse=typed)) == expected
    # Le fichier garde les lignes et l'ordre de l'écran (CA-8).
    exported = office.get(EXPORT, {"etat": "toutes", "q": typed}).content.decode("utf-8-sig")
    assert _streets(town, re.findall(r"^\"?(\d{4}-\d{4,})", exported, re.M)) == expected


def test_the_whole_number_comes_before_those_it_starts(office, bureau, town):
    assert _streets(town, group(bureau, "rue de l'exemple 1"))[0] == "Rue de l'Exemple 1"
    # Sans type de voie, la commune seule passe encore après la rue.
    assert _streets(town, group(bureau, "exemple"))[-2:] == [
        "Avenue du Lac 8",
        "Rue de la Gare 4",
    ]


@pytest.mark.parametrize("typed", ["Ch. de l'Exemple", "chemin de l'exemple", "Exemple, chem."])
def test_a_road_type_is_a_whole_word_once_another_follows(bureau, town, typed):
    found = _streets(town, group(bureau, typed))
    assert found[0] == "Chemin de l'Exemple 5"
    if not typed.endswith("chem."):  # le dernier mot n'est peut-être pas fini
        assert found == ["Chemin de l'Exemple 5"]


def test_a_road_type_alone_is_the_start_of_a_word(bureau, town):
    """« Rue » en train d'être tapé peut devenir « Ruelle »."""
    assert "Ruelle de l'Exemple 3" in _streets(town, group(bureau, "rue"))
    assert _streets(town, group(bureau, "ruelle exemple")) == ["Ruelle de l'Exemple 3"]


def test_a_name_that_is_also_a_town_keeps_its_place(office, bureau, town):
    """« Gérance de l'Exemple », M. Exemple : trouvés par leur nom, leurs travaux ne passent pas à
    la fin parce qu'ils sont à Exempleville. Ce que seule la commune a fait trouver, si."""
    gare = Intervention.objects.get(number=town["Rue de la Gare 4"])
    lac = Intervention.objects.get(number=town["Avenue du Lac 8"])
    gare.requester = factories.requester("Gérance de l'Exemple")
    gare.save()
    lives(factories.person("M. Kai Exemple"), lac.location, date(2020, 1, 1))
    typed = ["exemple", "gérance de l'exemple", "Kai Exemple"]
    found = [_streets(town, group(bureau, text)) for text in typed]
    assert found[0][:2] == ["Avenue du Lac 8", "Chemin de l'Exemple 5"]
    assert found[1:] == [["Rue de la Gare 4"], ["Avenue du Lac 8"]]
    gare.requester = lac.requester
    gare.save()
    assert _streets(town, group(bureau, "exemple"))[-1] == "Rue de la Gare 4"


def test_the_page_says_the_order_it_shows(office, town):
    """Sous la liste : la rue cherchée d'abord, seulement quand quelque chose est cherché."""
    first = "Si vous cherchez une rue, elle passe en premier."
    for filters, said in (({"q": "exemple"}, 1), ({"adresse": "exemple"}, 1), ({}, 0)):
        page = office.get(SUIVI, {"etat": "toutes", **filters}).content.decode()
        assert page.count(first) == said, filters


def test_the_town_never_hides_the_date_order(office, bureau, town):
    """Rien d'une adresse dans ce qui est tapé : le plus récent d'abord, comme avant."""
    assert _streets(town, group(bureau, "fuite")) == sorted(
        town, key=lambda address: town[address], reverse=True
    )
    assert tracking(office, "fuite") == group(bureau, "fuite")
