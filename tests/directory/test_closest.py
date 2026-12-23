"""« Vouliez-vous dire : … ? » quand rien n'est trouvé (constat R09-9, D-783). Données fictives."""

import re
from html import unescape

import pytest
from django.urls import reverse

from apps.directory.closest import closest, distance
from apps.directory.models import Requester
from tests import factories

pytestmark = pytest.mark.django_db

LINK = re.compile(r'<p class="closest">.*?</p>', re.S)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def known(bureau):
    factories.person("Mme Camille Modèle")
    factories.person("M. Paul Exemple")
    Requester.objects.create(name="Régie Exemple SA", kind="regie")
    factories.company(bureau, name="Serrurerie Fictive")
    for number in ("1", "26"):
        factories.building(street="Rue du Courriel", number=number)
    factories.building(street="Av. de l'Essai", number="3")


def _proposed(client, page: str, text: str) -> list[tuple[str, str]]:
    content = client.get(reverse(page), {"q": text}).content.decode()
    if not (block := LINK.search(content)):
        return []
    return [
        (unescape(url), unescape(name))
        for url, name in re.findall(r'<a href="([^"]+)">([^<]+)</a>', block[0])
    ]


@pytest.mark.parametrize("page", ["directory:index", "search"])
@pytest.mark.parametrize(
    ("typed", "name"),
    [
        ("Camile Modèle", "Mme Camille Modèle"),
        ("camille moedle", "Mme Camille Modèle"),  # deux lettres interverties
        ("Monsieur Exmple", "M. Paul Exemple"),
        ("regie exmple", "Régie Exemple SA"),
        ("serurerie", "Serrurerie Fictive"),
        ("rue de courier 26", "Rue du Courriel"),
        ("avenue de l'essay", "Av. de l'Essai"),
    ],
)
def test_a_name_with_a_mistake_is_proposed(office, known, page, typed, name):
    proposed = _proposed(office, page, typed)
    assert proposed[0][1] == name
    # Le lien refait la recherche, et trouve.
    found = office.get(reverse(page) + proposed[0][0]).content.decode()
    assert "Aucun résultat" not in found and "row-card" in found


def test_a_street_is_proposed_once(office, known):
    assert _proposed(office, "directory:index", "rue du courier") == [
        ("?q=Rue%20du%20Courriel", "Rue du Courriel")
    ]


@pytest.mark.parametrize("typed", ["zzzzzz", "Camille Zzzzz", "zz", "078 000 99 99", "1234", "Kai"])
def test_what_looks_like_nothing_proposes_nothing(office, known, typed):
    assert _proposed(office, "directory:index", typed) == []


def test_five_names_at_most_the_nearest_first():
    for name in ("Ada", "Bea", "Kai", "Lou", "Noé", "Zoé"):
        factories.person(f"{name} Modèle")
    factories.person("Yael Modela")
    assert closest("Modèla") == [
        "Yael Modela",
        *(f"{n} Modèle" for n in ("Ada", "Bea", "Kai", "Lou")),
    ]


def test_nothing_is_reread_when_something_is_found(office, known, monkeypatch):
    def never(text):
        raise AssertionError(text)

    monkeypatch.setattr("apps.directory.views.closest", never)
    page = office.get(reverse("directory:index"), {"q": "Camille"}).content.decode()
    assert "Mme Camille Modèle" in page and "Vouliez-vous dire" not in page


@pytest.mark.parametrize(
    ("typed", "word", "letters"),
    [
        ("modele", "modele", 0),
        ("model", "modele", 0),  # le début d'un mot suffit, comme dans la recherche
        ("modelle", "modele", 1),
        ("moedle", "modele", 1),
        ("cammil", "camille", 1),
        ("exmpel", "exemple", 2),
        ("modelebis", "modele", 3),  # plus de deux : « trop loin », sans compter plus loin
        ("exemplaire", "modele", 3),
    ],
)
def test_the_letters_between_two_words(typed, word, letters):
    assert distance(typed, word, 2) == letters


def test_the_field_never_reads_the_names(login_client, technicien, known):
    client = login_client(technicien)
    for page in ("directory:index", "search"):
        assert client.get(reverse(page), {"q": "Camile Modèle"}).status_code == 403
