"""Groupe « Documents » de la recherche globale (lot F8 ; T027, R6, R7, FR-020).

Le nombre du groupe est celui de sa liste « Voir tout » (vue « Tous les fichiers » filtrée par
le texte) ; les droits sont ceux de la rubrique ; le texte n'est jamais un motif.
"""

import pytest
from django.urls import reverse

from apps.core import search
from apps.documents import catalog
from apps.documents.search import DocumentSearch
from apps.interventions.attachments import add_attachment
from apps.interventions.models import AttachmentKind
from tests import factories
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db


def test_the_group_is_registered_in_its_place():
    assert "documents" in search.registered()
    keys = [key for key, _ in search.providers()]
    assert keys.index("documents") == keys.index("chantiers") + 1


def test_the_count_is_the_count_of_its_list(bureau):
    mine = factories.planned(bureau, [], make.today())
    for index in range(12):
        factories.document(bureau, label=f"Plan étage {index}")
    add_attachment(mine, test_files.pdf("plan-cave.pdf"), kind=AttachmentKind.BON, actor=bureau)
    factories.document(bureau, label="Notice chaudière")
    group = DocumentSearch().search(bureau, "plan")
    listed = catalog.Filters.from_query({"vue": "tous", "q": "plan"})
    assert group.total == catalog.count(bureau, listed) == 13
    assert len(group.hits) == search.SHOWN
    assert group.more_url == f"{reverse('documents:list')}?vue=tous&q=plan"
    hit = group.hits[0]
    assert hit.url.startswith("/") and hit.icon.startswith("i-")


def test_accents_and_order_of_words_do_not_count(bureau):
    factories.document(bureau, label="Schéma de l'étage")
    assert DocumentSearch().search(bureau, "ETAGE schema").total == 1
    assert DocumentSearch().search(bureau, "tage") is None  # le début d'un mot seulement


def test_special_characters_are_text(bureau):
    factories.document(bureau, label="Plan 100% (v2)")
    assert DocumentSearch().search(bureau, "(.*") is None
    assert DocumentSearch().search(bureau, "%") is None
    assert DocumentSearch().search(bureau, "v2").total == 1


def test_the_worker_rules_apply(bureau, technicien):
    mine = factories.planned(bureau, [technicien], make.today())
    factories.document(bureau, intervention=mine, label="Plan montré", team_visible=True)
    factories.document(bureau, intervention=mine, label="Plan caché")
    factories.document(bureau, intervention=mine, label="Plan aux prix", has_prices=True)
    assert DocumentSearch().search(technicien, "plan").total == 1
    assert DocumentSearch().search(bureau, "plan").total == 3


def test_the_search_page_shows_the_documents_group(office, bureau):
    factories.document(bureau, label="Plan du toit")
    page = office.get(reverse("search"), {"q": "toit"}).content.decode()
    assert "Documents" in page and "Plan du toit" in page
    assert "/documents/?vue=tous&amp;q=toit" in page


def test_the_group_reads_a_fixed_number_of_times(bureau):
    """Régies, immeubles et chantiers (une lecture chacun, recette R22-5, D-800), nombre et premiers
    fichiers (une), dix rangées (une), puis une lecture par sorte d'objet lié présente
    (interventions, chantiers, immeubles, lieux, auteurs) : jamais plus, quel que soit le nombre
    de résultats (T12)."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    mine = factories.planned(bureau, [], make.today())
    location = mine.location

    def one_of_each(index):
        factories.document(bureau, label=f"Plan rangé {index}")
        factories.document(bureau, intervention=mine, label=f"Plan intervention {index}")
        factories.document(bureau, location=location, label=f"Plan lieu {index}")
        factories.document(bureau, building=location.building, label=f"Plan immeuble {index}")
        add_attachment(
            mine, test_files.pdf(f"plan-{index}.pdf"), kind=AttachmentKind.DOCUMENT, actor=bureau
        )

    one_of_each(0)
    with CaptureQueriesContext(connection) as few:
        DocumentSearch().search(bureau, "plan")
    for index in range(1, 4):
        one_of_each(index)
    with CaptureQueriesContext(connection) as many:
        group = DocumentSearch().search(bureau, "plan")
    assert group.total == 20 and len(group.hits) == search.SHOWN
    assert len(many) == len(few) <= 3 + 2 + 5


def test_nothing_found_reads_no_file_twice(bureau, django_assert_num_queries):
    """Régies, immeubles, chantiers, puis les fichiers : une lecture chacun (D-800)."""
    factories.document(bureau, label="Notice")
    with django_assert_num_queries(4):
        assert DocumentSearch().search(bureau, "plan") is None
