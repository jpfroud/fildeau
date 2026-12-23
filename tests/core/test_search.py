"""Recherche globale (lot F8, T010 et T011 ; R6, R7, D-283, FR-016 à FR-021).

Le registre du socle (``apps/core/search.py``), la correspondance du texte (sans accents ni
casse, en Python comme en SQL) et la page ``/recherche/``. Données fictives seulement.
"""

import re

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.db.models import TextField, Value
from django.urls import reverse

from apps.core import search
from apps.directory import normalize

URL = "/recherche/"
SAMPLES = (
    "Sécheron",
    "Œuvre d'Ærø",
    "Straße",
    "Hélène Évêque",
    "naïve Ça",
    "Ångström Žižkov",
    "MAJUSCULES et minuscules",
    "l'évier ½ pouce, tuyau ¾",
    "Crème brûlée",
    "São Paulo Øster",
    "Ĳssel ŀl",
    "e\u0301te\u0301 (lettres décomposées)",
)


# Correspondance du texte -----------------------------------------------------------------


@pytest.mark.parametrize("text", SAMPLES)
def test_python_fold_gives_the_words_of_the_directory(text):
    """Les mots de ``fold`` sont ceux de ``directory.normalize`` : ce qui est tapé et ce qui
    est cherché en SQL sont ramenés aux mêmes lettres."""
    assert re.findall(r"[a-z0-9]+", search.fold(text)) == normalize.tokens(text)
    assert search.words(text) == normalize.tokens(text)


def test_every_letter_of_the_table_folds_like_the_directory():
    for char in search.FOLDED_CHARACTERS:
        assert search.words(f"a{char}b") == normalize.tokens(f"a{char}b"), repr(char)


@pytest.mark.django_db
def test_sql_fold_is_the_python_fold():
    """L'expression SQL et ``fold`` font exactement la même chose, lettre par lettre."""
    text = " ".join([*SAMPLES, *search.FOLDED_CHARACTERS, "ABC xyz 0123 %_\\"])
    user = get_user_model().objects.create_user("pliage.test", role="bureau")
    folded = (
        get_user_model()
        .objects.filter(pk=user.pk)
        .annotate(folded=search.folded(Value(text, output_field=TextField())))
        .values_list("folded", flat=True)
        .get()
    )
    assert folded == search.fold(text)


def test_enough_needs_two_letters_or_digits():
    for text in ("", " ", "a", "é", "-", "a-", "%%", "«»"):
        assert not search.enough(text), text
    for text in ("ab", "é1", "12", "a b", "œ"):
        assert search.enough(text), text


@pytest.fixture
def people(make_user):
    names = {
        "helene": ("Hélène", "Évêque"),
        "michel": ("Michel", "Lehmann"),
        "percent": ("Ana%", "Sous_Trait"),
    }
    return {
        key: make_user(f"{key}.test", first_name=first, last_name=last)
        for key, (first, last) in names.items()
    }


def _matching(field, typed):
    found = get_user_model().objects.filter(search.matching(field, search.words(typed)))
    return set(found.values_list("username", flat=True))


def _containing(field, typed):
    found = get_user_model().objects.filter(search.containing(field, typed))
    return set(found.values_list("username", flat=True))


def test_matching_finds_the_start_of_any_word_without_accents(people):
    assert _matching("first_name", "hel") == {"helene.test"}
    assert _matching("first_name", "HÉLÈ") == {"helene.test"}
    # « hel » est dans « Michel », mais ne commence aucun de ses mots.
    assert "michel.test" not in _matching("first_name", "hel")
    assert _matching("last_name", "eveque") == {"helene.test"}
    assert _matching("last_name", "trait") == {"percent.test"}


def test_matching_needs_every_typed_word(people):
    full_name = search.full_text("first_name", "last_name")
    found = get_user_model().objects.filter(search.matching(full_name, ["eveque", "hel"]))
    assert set(found.values_list("username", flat=True)) == {"helene.test"}
    found = get_user_model().objects.filter(search.matching(full_name, ["eveque", "mich"]))
    assert not found.exists()


# Bords d'un mot que la règle sans TRANSLATE (R22-1) lit sur le texte non ramené : accents
# posés à part après une lettre, après un signe ou en tête, lettre multiple collée au mot,
# exposant, majuscule, retour à la ligne.
EDGES = [
    "x\u0301abc",
    "-\u0301abc",
    "\u0301abc",
    "\u0301\u0308abc d\u0327e",
    "½abc",
    "Œuvre ßtraße",
    "²abc ª1",
    "Xabc",
    "ligne\nabc",
    "e\u0301e\u0300 é",
]


def test_the_rule_finds_exactly_what_fold_finds(make_user):
    """``matching`` lit le texte sans TRANSLATE (T042, R22-1) et ne trouve ni plus ni moins :
    pour chaque début de mot de chaque exemple (lettres accentuées, ligatures, majuscules,
    accents posés à part, bords de mot, toutes les lettres de la table), la base trouve
    exactement ce que ``fold`` trouve en Python."""
    texts = [*SAMPLES, *EDGES, *(f"a{char}b {char}x" for char in search.FOLDED_CHARACTERS)]
    users = {
        make_user(f"pli{index}.test", first_name=text).username: text
        for index, text in enumerate(texts)
    }
    typed = {
        word[:size]
        for text in texts
        for word in search.words(text)
        for size in range(1, len(word) + 1)
    }
    rows = get_user_model().objects.filter(username__in=users)
    for word in sorted(typed):
        rule = rf"(^|[^a-z0-9]){re.escape(word)}"
        expected = {name for name, text in users.items() if re.search(rule, search.fold(text))}
        found = rows.filter(search.matching("first_name", [word]))
        assert set(found.values_list("username", flat=True)) == expected, word


def test_a_road_type_followed_by_a_word_is_a_whole_word(make_user):
    """R22-2 (D-795) : la même réponse que la règle écrite sur le texte ramené, pour chaque
    écriture d'un type de voie ; le dernier mot tapé, lui, n'est peut-être pas fini."""
    texts = ["Rue Démo", "Ruelle Démo", "Démo, RUE", "Av. Démo", "Avenue Démo", "Avant Démo"]
    texts += ["Ch\u0301. Démo", "Cheminée Démo", "chemin Démo", "Charles Démo", "\u00c0-ch. démo"]
    texts += [f"{char}rue{char} demo" for char in search.FOLDED_CHARACTERS[::25]]
    users = {
        make_user(f"voie{index}.test", first_name=text).username: text
        for index, text in enumerate(texts)
    }
    rows = get_user_model().objects.filter(username__in=users)
    for typed, whole in (("rue", "rue"), ("ch", "chemin|ch|chem"), ("avenue", "avenue|av|ave")):
        rule = rf"(^|[^a-z0-9])({whole})($|[^a-z0-9])"
        expected = {name for name, text in users.items() if re.search(rule, search.fold(text))}
        found = rows.filter(search.matching("first_name", [typed, "demo"]))
        assert set(found.values_list("username", flat=True)) == expected, typed
        assert re.search(search.key_patterns([typed, "demo"])[0], "4 chemin rue avenue demo")
    assert rows.filter(search.matching("first_name", ["demo", "rue"])).count() > len(expected)


@pytest.mark.parametrize("typed", ["%", "_", "\\", "(", "*", '"', "<b>", "'", "%%", ".*"])
def test_special_characters_are_text(people, typed):
    """Tout caractère est cherché comme du texte (FR-019) : ni joker, ni motif, ni erreur."""
    assert _matching("first_name", typed) == set()
    found = _containing("first_name", typed)
    assert found == ({"percent.test"} if typed in ("%",) else set())
    assert _containing("last_name", "_") == {"percent.test"}


def test_containing_finds_a_part_without_accents(people):
    assert _containing("first_name", "ELE") == {"helene.test"}
    assert _containing("last_name", "vêq") == {"helene.test"}
    assert _containing("last_name", "veq") == {"helene.test"}


# Registre ----------------------------------------------------------------------------------


class FakeProvider:
    def __init__(self, title, hits=1, total=None):
        self.title = title
        self.hits = hits
        self.total = total
        self.calls = []

    def search(self, user, text):
        self.calls.append(text)
        if not self.hits:
            return None
        shown = [
            search.Hit(f"{self.title} {index}", "Détail fictif", f"/fictif/{index}/", "i-file")
            for index in range(min(self.hits, search.SHOWN))
        ]
        return search.Group(self.title, self.total or self.hits, shown, "/fictif/")


def test_an_unknown_key_is_refused():
    with pytest.raises(ImproperlyConfigured):
        search.register("inconnue", FakeProvider("Inconnue"))


def test_every_registered_provider_has_a_key_of_the_order():
    assert set(search.registered()) <= set(search.ORDER)
    keys = [key for key, _ in search.providers()]
    assert keys == [key for key in search.ORDER if key in keys]


def test_every_key_of_the_order_has_its_provider():
    """Chaque rubrique inscrit son groupe, les documents compris (T027)."""
    assert set(search.ORDER) - set(search.registered()) == set()


def test_the_order_of_the_groups_is_fixed():
    assert search.ORDER == (
        "interventions",
        "chantiers",
        "documents",
        "immeubles",
        "demandeurs",
        "personnes",
        "entreprises",
        "employes",
        "depot",
        "bons",
        "groupes",
        "vehicules",
    )


# Page ``/recherche/`` ----------------------------------------------------------------------


@pytest.fixture
def fake_registry(monkeypatch):
    providers = {
        "interventions": FakeProvider("Interventions", hits=12, total=27),
        "immeubles": FakeProvider("Immeubles", hits=2),
        "employes": FakeProvider("Employés", hits=0),
        "groupes": FakeProvider("Groupes de discussion", hits=1),
    }
    monkeypatch.setattr(search, "_providers", dict(providers))
    return providers


@pytest.mark.django_db
def test_the_technician_gets_403_and_no_search_field(login_client, technicien):
    client = login_client(technicien)
    assert client.get(URL, {"q": "fuite"}).status_code == 403
    home = client.get(reverse("home")).content.decode()
    assert 'id="recherche-globale"' not in home
    assert f'href="{URL}"' not in home


@pytest.mark.django_db
def test_anonymous_goes_to_the_login(client):
    response = client.get(URL, {"q": "fuite"})
    assert response.status_code == 302 and "/connexion/" in response["Location"]


@pytest.mark.django_db
@pytest.mark.parametrize("typed", ["", "a", " é ", "-", "%"])
def test_too_short_asks_for_two_letters_without_searching(
    login_client, bureau, fake_registry, typed
):
    page = login_client(bureau).get(URL, {"q": typed}).content.decode()
    assert all(not provider.calls for provider in fake_registry.values())
    if typed.strip():
        assert "Tapez au moins deux lettres ou chiffres" in page


@pytest.mark.django_db
def test_groups_in_the_fixed_order_with_their_count(login_client, direction, fake_registry):
    page = login_client(direction).get(URL, {"q": "fuite"}).content.decode()

    def heading(name):
        return page.index(f'class="search-group-name">{name}<')

    assert heading("Interventions") < heading("Immeubles") < heading("Groupes de discussion")
    # Un groupe vide n'est pas montré ; dix résultats au plus, et le nombre de la liste.
    assert 'class="search-group-name">Employés<' not in page
    assert page.count("Interventions ") >= 10 and "Interventions 10" not in page
    assert "27 résultats" in page and "2 résultats" in page and "1 résultat<" in page
    assert page.count('href="/fictif/"') == 3
    assert all(provider.calls == ["fuite"] for provider in fake_registry.values())


@pytest.mark.django_db
def test_the_text_is_cut_to_100_characters(login_client, bureau, fake_registry):
    login_client(bureau).get(URL, {"q": "  " + "x" * 150 + "  "})
    assert fake_registry["interventions"].calls == ["x" * 100]


@pytest.mark.django_db
def test_no_result_says_so_and_escapes_the_text(login_client, bureau, monkeypatch):
    monkeypatch.setattr(search, "_providers", {"immeubles": FakeProvider("Immeubles", hits=0)})
    page = login_client(bureau).get(URL, {"q": "<b>rien</b>"}).content.decode()
    assert "Aucun résultat pour « &lt;b&gt;rien&lt;/b&gt; »" in page
    assert "<b>rien</b>" not in page


@pytest.mark.django_db
def test_the_page_has_its_own_field_and_not_the_header_one(login_client, bureau, fake_registry):
    page = login_client(bureau).get(URL, {"q": "fuite"}).content.decode()
    assert page.count('name="q"') == 1
    assert 'value="fuite"' in page
    assert "<title>Recherche" in page


@pytest.mark.django_db
def test_every_real_group_on_one_page_with_one_read_each(login_client, bureau):
    """Les vrais fournisseurs ensemble : un groupe par rubrique, une lecture chacun (deux pour
    les personnes, avec leur logement actuel ; deux pour les interventions, avec l'état de leurs
    urgences ouvertes, N-G10), quel que soit le nombre de résultats (T12).
    Les documents, sans résultat ici, lisent leur nombre en une lecture ; avec des résultats,
    leur nombre fixe de lectures est vérifié dans tests/documents/test_search.py."""
    from datetime import date

    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.directory.models import Occupancy
    from tests import factories
    from tests.worksites import make

    agency = factories.requester("Régie Témoin")
    building = factories.building(street="Rue du Témoin", managing_agency=agency)
    place = factories.location(building)
    person = factories.person("Camille Témoin")
    Occupancy.objects.create(person=person, location=place, start_date=date(2026, 1, 1))
    factories.intervention(bureau, agency, place, subject="Témoin d'essai")
    make.worksite(bureau, name="Villa Témoin")
    bureau.last_name = "Témoin"
    bureau.save(update_fields=["last_name"])
    factories.received_order(subject="Bon Témoin")
    factories.chat_group(bureau, name="Groupe Témoin")
    factories.article(bureau, name="Joint Témoin 40 mm")
    client = login_client(bureau)
    with CaptureQueriesContext(connection) as empty:
        client.get(URL)
    with CaptureQueriesContext(connection) as full:
        page = client.get(URL, {"q": "temoin"}).content.decode()
    for title in (
        "Interventions",
        "Chantiers",
        "Immeubles",
        "Clients et régies",
        "Personnes",
        "Employés",
        "Dépôt",
        "Bons reçus",
        "Groupes de discussion",
    ):
        assert f'class="search-group-name">{title}<' in page, title
    # Une lecture par groupe ; pour les personnes, deux de plus : qui elles sont (R09-21).
    assert len(full) - len(empty) <= len(search.providers()) + 3
