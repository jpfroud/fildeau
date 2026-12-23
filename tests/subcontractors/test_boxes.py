"""Encadrés de la fiche d'un chantier refusés par défaut au sous-traitant (spec 018, T031 ;
FR-015, revue R3 et T10).

Un encadré inscrit par une app du dessus (documents de l'immeuble, matériel du dépôt, ceux des
lots futurs) ne se montre au sous-traitant que s'il est inscrit avec ``subcontractors=True`` ;
sinon sa fonction n'est même pas appelée pour lui. Aucun ne l'est dans ce lot.
"""

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.safestring import SafeString

from apps.worksites import boxes
from tests.worksites import make

pytestmark = pytest.mark.django_db


def fake_box(request, worksite):
    return SafeString('<p class="encadre-essai">Encadré fictif</p>')


def shared_box(request, worksite):
    return SafeString('<p class="encadre-partage">Encadré partagé</p>')


def never_for_him(request, worksite):
    assert not request.user.is_subcontractor, "encadré appelé pour un sous-traitant"
    return SafeString("")


@pytest.fixture
def plans_url(bureau, technicien, subcontractor):
    site = make.worksite(bureau, name="Villa Une")
    make.step(site, bureau, label="Carrelage", team=[technicien, subcontractor])
    return reverse("worksites:detail", args=[site.number]) + "?onglet=plans"


def test_a_box_is_refused_to_subcontractors_by_default(
    plans_url, login_client, technicien, subcontractor
):
    with boxes.use([fake_box, never_for_him]):
        assert "encadre-essai" in login_client(technicien).get(plans_url).content.decode()
        response = login_client(subcontractor).get(plans_url)
        assert response.status_code == 200
        assert "encadre-essai" not in response.content.decode()


def test_a_box_open_to_subcontractors_is_shown(plans_url, login_client, subcontractor):
    with boxes.use([]):
        boxes.register(shared_box, subcontractors=True)
        assert "encadre-partage" in login_client(subcontractor).get(plans_url).content.decode()


def test_the_papers_of_other_apps_are_never_read_for_him(
    plans_url, login_client, technicien, subcontractor
):
    """R52-4 : les documents de l'immeuble, parmi ceux du chantier, suivent la même règle."""

    def reader(user, worksite):
        assert not user.is_subcontractor, "documents lus pour un sous-traitant"
        return [
            boxes.Paper(
                pk=1,
                title="Plan fictif",
                original_name="plan.pdf",
                look="plan",
                url="/essai/",
                at=timezone.now(),
                origin="Immeuble",
            )
        ]

    with boxes.use(paper_readers=[reader]):
        page = login_client(technicien).get(plans_url).content.decode()
        assert "Plans (1)" in page and "Plan fictif" in page
        page = login_client(subcontractor).get(plans_url).content.decode()
        assert "Plans (0)" in page and "Plan fictif" not in page


def test_no_box_is_open_to_subcontractors_in_this_lot():
    assert boxes.open_to_subcontractors() == []
