"""Groupe « Chantiers » de la recherche globale et liste des chantiers (lot F8, T038).

Même règle que la liste sur « Tous » : un morceau du nom, du numéro, de la rue, de la localité
ou du client (bureau seulement), accents ignorés ; le nombre du groupe est celui de la liste.
Données fictives seulement.
"""

import re
from urllib.parse import urlencode

import pytest
from django.urls import reverse

from apps.core import search
from apps.worksites import services
from tests.worksites import make

pytestmark = pytest.mark.django_db

LIST = reverse("worksites:list")


def _group(user, text):
    return dict(search.providers())["chantiers"].search(user, text)


def _listed(client, text) -> set[str]:
    page = client.get(LIST, {"etat": "tous", "q": text}).content.decode()
    return set(re.findall(r'class="ws-row" href="/chantiers/([^/"]+)/"', page))


@pytest.mark.parametrize("typed", ["pâquis", "PAQUIS", "aquis", "essai pâq"])
def test_accents_are_ignored_in_the_list_and_the_group(office, bureau, typed):
    found = make.worksite(bureau, name="Villa des Pâquis")
    assert found.number in _listed(office, typed)
    (hit,) = _group(bureau, typed).hits
    assert hit.title == f"{found.number} · Villa des Pâquis"


def test_the_group_counts_like_the_list(office, bureau):
    for index in range(12):
        make.worksite(bureau, name=f"Immeuble Témoin {index}")
    make.worksite(bureau, name="Autre maison")
    group = _group(bureau, "temoin")
    assert group.total == len(_listed(office, "temoin")) == 12
    assert len(group.hits) == search.SHOWN
    assert group.more_url == f"{LIST}?{urlencode({'etat': 'tous', 'q': 'temoin'})}"


def test_a_hit_shows_the_place_and_the_client_to_the_office(bureau):
    found = make.worksite(bureau, name="Villa Témoin")
    (hit,) = _group(bureau, "temoin").hits
    assert hit.detail == f"{make.STREET} {found.building.number}, {make.CITY} · {make.CLIENT}"
    assert hit.url == reverse("worksites:detail", args=[found.number])
    assert hit.icon == "i-helmet"


def test_cancelled_worksites_come_last_and_say_so(bureau):
    cancelled = make.worksite(bureau, name="Villa Témoin annulée")
    services.cancel(cancelled, actor=bureau)
    make.worksite(bureau, name="Villa Témoin active")
    hits = _group(bureau, "temoin").hits
    assert [hit.title.split(" · ")[1] for hit in hits] == [
        "Villa Témoin active",
        "Villa Témoin annulée",
    ]
    assert hits[1].detail.endswith("annulé")


def test_the_field_worker_never_searches_by_the_client(bureau, technicien):
    """Le fournisseur suit les droits de la liste : ses chantiers seulement, sans le client."""
    mine = make.worksite(bureau, name="Villa Témoin", team=[technicien])
    make.worksite(bureau, name="Villa Témoin ailleurs")
    (hit,) = _group(technicien, "temoin").hits
    assert hit.url == reverse("worksites:detail", args=[mine.number])
    assert make.CLIENT not in hit.detail
    assert _group(technicien, "chantier essai") is None  # le nom du client


def test_one_query_for_the_group(bureau, django_assert_num_queries):
    make.worksite(bureau, name="Villa Témoin")
    with django_assert_num_queries(1):
        _group(bureau, "temoin")
