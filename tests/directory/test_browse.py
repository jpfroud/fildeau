"""Répertoire parcourable sans rien taper (cahier de recette, V15 ; relecture iOS, R-9 ; D-533).

Sans recherche : les premiers de chaque sorte par ordre alphabétique, leur nombre et « Voir
tout » ; vide, il dit qu'il se remplit avec les demandes ou l'import. L'aide du champ est courte
(« Nom, adresse, entreprise »). Le répertoire reste au bureau.
"""

import pytest
from django.urls import reverse

from tests import factories

pytestmark = pytest.mark.django_db
URL = reverse("directory:index")
NAMES = [f"Régie Exemple {letter}" for letter in "LKJIHGFEDCBA"]


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


def test_an_empty_directory_says_how_it_fills(office, login_client, direction):
    page = office.get(URL).content.decode()
    assert "Le répertoire est vide" in page and "demandes" in page
    # L'import est à la Direction seule : le Bureau n'est pas envoyé vers une page refusée.
    where = "«&nbsp;Tableaux&nbsp;», onglet «&nbsp;Import&nbsp;»"
    assert where not in page and "La Direction peut aussi importer" in page
    assert where in login_client(direction).get(URL).content.decode()
    assert "Nom, adresse, entreprise" in page
    assert "Client ou régie, adresse, personne ou entreprise" not in page


def test_without_a_search_the_first_of_each_kind_then_see_all(office, bureau):
    for name in NAMES:
        factories.requester(name=name)
    factories.building(street="Rue Exemple", number="3")
    factories.person(name="Camille Exemple")
    factories.company(bureau, name="Carrelage Exemple SA")
    page = office.get(URL).content.decode()
    assert "Le répertoire est vide" not in page
    assert "Clients et régies (12)" in page
    shown = sorted(NAMES)[:10]
    assert [page.index(name) for name in shown] == sorted(page.index(name) for name in shown)
    assert sorted(NAMES)[10] not in page and sorted(NAMES)[11] not in page
    assert 'href="?tout=clients">Voir tout</a>' in page
    for title in ("Immeubles (1)", "Personnes (1)", "Entreprises sous-traitantes (1)"):
        assert title in page
    assert 'href="?tout=immeubles">Voir tout</a>' not in page  # tout est déjà écrit
    full = office.get(URL, {"tout": "clients"}).content.decode()
    assert all(name in full for name in NAMES)
    assert [full.index(name) for name in sorted(NAMES)] == sorted(
        full.index(name) for name in NAMES
    )
    assert "Immeubles (1)" not in full


def test_the_pages_of_see_all_are_also_above_the_list(office):
    """Décision 9, point 6 de f4 dans « décidé contre fait » : « Voir tout » d'une sorte a son
    changement de page au-dessus de la liste aussi, seulement s'il y a plus d'une page ;
    « Tout le répertoire » reste une seule fois, en bas."""
    for index in range(51):
        factories.requester(name=f"Régie Essai {index:02d} SA")
    page = office.get(reverse("directory:index"), {"tout": "clients"}).content.decode()
    top = page.index('aria-label="Pages, en haut de la liste"')
    assert top < page.index('class="row-list"') < page.index('aria-label="Pages"')
    assert page.count("Page 1 sur 2") == 2 and page.count("Tout le répertoire</a>") == 1
    page = office.get(reverse("directory:index"), {"tout": "immeubles"}).content.decode()
    assert "en haut de la liste" not in page


def test_seeing_all_of_an_empty_kind_shows_the_whole_directory(office):
    factories.building(street="Rue Exemple", number="3")
    page = office.get(URL, {"tout": "clients"}).content.decode()
    assert "Le répertoire est vide" not in page and "Immeubles (1)" in page


def test_the_field_never_opens_the_directory(field):
    assert field.get(URL).status_code == 403
    assert field.get(URL, {"tout": "clients"}).status_code == 403
