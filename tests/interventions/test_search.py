"""Groupe « Interventions » de la recherche globale et prédicat des listes (lot F8, T012).

Le prédicat commun (``tracking._search``) gagne l'objet et la description, par début de mot
et sans accents (R7) ; le groupe compte et cherche comme le suivi, dans tous les états, vers
lequel mène « Voir tout » (revue technique, R5). Données fictives seulement.
"""

import re
from urllib.parse import urlencode

import pytest
from django.urls import reverse

from apps.core import search
from apps.interventions import tracking
from apps.interventions.access import interventions_visible_to
from tests import factories

pytestmark = pytest.mark.django_db

SUIVI = reverse("billing:tracking")
ROW_NUMBER = re.compile(r'<td class="number">.*?<a href="[^"]+">(\d{4}-\d{4,})</a>', re.S)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _group(user, text):
    return dict(search.providers())["interventions"].search(user, text)


def _tracking(client, text) -> set[str]:
    page = client.get(SUIVI, {"etat": "toutes", "q": text}).content.decode()
    return set(ROW_NUMBER.findall(page))


@pytest.fixture
def boiler(bureau):
    return factories.intervention(
        bureau, subject="Chauffe-eau en panne", description="Plus d'eau chaude depuis lundi."
    )


@pytest.mark.parametrize(
    "typed", ["chauffe", "Chauffe-eau", "CHAUFFE EAU", "panne chauffe", "lundi chauffe", "depuis"]
)
def test_lists_find_by_subject_and_description(office, boiler, typed):
    assert boiler.number in _tracking(office, typed)


@pytest.mark.parametrize("typed", ["auffe", "anne", "chaude-froide", "mardi"])
def test_subject_and_description_by_the_start_of_words_only(office, boiler, typed):
    assert boiler.number not in _tracking(office, typed)


def test_accents_and_ligatures_are_ignored(office, bureau):
    found = factories.intervention(bureau, subject="Évier bouché", description="Cœur du siphon.")
    for typed in ("evier", "EVIER", "bouche", "coeur", "cœur"):
        assert found.number in _tracking(office, typed), typed


def test_every_list_of_the_shared_search_gains_the_subject(office, bureau):
    """« À planifier » (décision 27) passe par ``tracking.searched``."""
    planned = factories.intervention(bureau, subject="Robinet qui goutte")
    for name in ("interventions:list",):
        page = office.get(reverse(name), {"q": "goutte"}).content.decode()
        assert reverse("interventions:detail", args=[planned.number]) in page, name


def test_the_group_counts_like_the_tracking_list(office, bureau):
    for _ in range(12):
        factories.intervention(bureau, description="Fuite fictive sous l'évier.")
    factories.intervention(bureau, description="Radiateur froid.")
    group = _group(bureau, "fuite")
    listed = tracking.filter_interventions(
        interventions_visible_to(bureau), {"etat": tracking.ALL, "q": "fuite"}
    )
    assert group.total == listed.count() == 12
    assert len(group.hits) == search.SHOWN
    # Les dix premiers dans l'ordre du suivi.
    assert [hit.url for hit in group.hits] == [
        reverse("interventions:detail", args=[found.number]) for found in listed[:10]
    ]
    assert group.more_url == f"{SUIVI}?{urlencode({'etat': 'toutes', 'q': 'fuite'})}"
    assert len(_tracking(office, "fuite")) == 12


def test_a_hit_shows_number_subject_kind_address_and_state(bureau, boiler):
    factories.force_status(boiler, "facturee")
    (hit,) = _group(bureau, "chauffe").hits
    assert hit.title == f"{boiler.number} · Chauffe-eau en panne"
    assert hit.detail == f"Dépannage · {boiler.location.building} · Facturée"
    # Un entretien (F14) le dit, comme sa pastille sur les autres écrans.
    type(boiler).objects.filter(pk=boiler.pk).update(kind="entretien")
    (hit,) = _group(bureau, "chauffe").hits
    assert hit.detail.startswith("Entretien · ")
    assert hit.url == reverse("interventions:detail", args=[boiler.number])
    assert hit.icon == "i-wrench"


def test_nothing_found_gives_no_group(bureau, boiler):
    assert _group(bureau, "introuvable") is None


def test_one_query_for_the_group(bureau, boiler, django_assert_num_queries):
    """Les interventions en une requête ; l'état de leurs urgences ouvertes, à côté de l'état
    de chaque carte (N-G10), en une autre, toujours une seule (T023)."""
    with django_assert_num_queries(2):
        _group(bureau, "chauffe")


def test_the_field_worker_only_finds_assigned_interventions(bureau, technicien, boiler):
    """Le fournisseur applique lui-même les droits (la page est réservée au bureau)."""
    assert _group(technicien, "chauffe") is None
