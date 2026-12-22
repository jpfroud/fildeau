"""Objets des chantiers ouverts au sous-traitant (spec 018, T029 ; FR-020, SC-001, TM-071).

Pour chaque route ouverte des chantiers : l'objet d'un de ses chantiers est permis ; celui d'un
autre chantier, un objet absent, un chantier annulé ou une étape retirée répondent 403, comme
toute adresse qui n'est pas la sienne, sans rien révéler. Un document « bureau seulement » ou
« contient des prix » lui répond 403 et n'est compté nulle part. Aux mêmes adresses, technicien
et bureau gardent leurs réponses (404 du technicien hors de ses chantiers). Données fictives.
"""

import pytest
from django.urls import reverse

from apps.worksites import files
from apps.worksites import services as worksite_services
from apps.worksites.models import DocumentKind, Photo
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db

ABSENT = 999999


def add_plan(site, actor, *, prices=False, visible=True, name="plan-essai.pdf"):
    return files.add_document(
        site,
        test_files.pdf(name),
        actor=actor,
        kind=DocumentKind.PLAN,
        label="",
        has_prices=prices,
        team_visible=visible,
    )


class Place:
    """Un chantier, une étape de l'équipe donnée, une photo et une observation du chantier (pas
    de l'étape : une étape qui en a ne se retire pas) et un plan montré à l'équipe."""

    def __init__(self, bureau, *, name, team):
        self.site = make.worksite(bureau, name=name)
        self.step = make.step(self.site, bureau, label="Carrelage", team=team)
        self.photo = make.photo(self.site, bureau)
        self.observation = files.add_observation(
            self.site, actor=bureau, text="Observation fictive"
        )
        self.plan = add_plan(self.site, bureau)

    def reads(self, *, photo=None, document=None, step=None) -> dict:
        number = self.site.number
        photo = self.photo.pk if photo is None else photo
        document = self.plan.pk if document is None else document
        step = self.step.pk if step is None else step
        return {
            "detail": reverse("worksites:detail", args=[number]),
            "photo_add": reverse("worksites:photo_add", args=[number]),
            "observation_add": reverse("worksites:observation_add", args=[number]),
            "photo": reverse("worksites:photo", args=[number, photo]),
            "photo_open": reverse("worksites:photo_open", args=[number, photo]),
            "photo_thumb": reverse("worksites:photo_thumb", args=[number, photo]),
            "document_file": reverse("worksites:document_file", args=[number, document]),
            # Annonce de la fin d'une de ses étapes : sa page à lui seul (politique
            # « subcontractor » : 403 au technicien et au bureau, T035).
            "step_announce": reverse("worksites:step_announce", args=[number, step]),
            # Document envoyé par l'équipe de son étape (lot L5, rang 17) : le bureau est mené
            # à son propre formulaire.
            "document_send": reverse("worksites:document_send", args=[number]),
        }

    def removals(self, *, photo=None, observation=None) -> dict:
        number = self.site.number
        photo = self.photo.pk if photo is None else photo
        observation = self.observation.pk if observation is None else observation
        return {
            "photo_remove": reverse("worksites:photo_remove", args=[number, photo]),
            "observation_remove": reverse(
                "worksites:observation_remove", args=[number, observation]
            ),
        }


@pytest.fixture
def mine(bureau, subcontractor):
    return Place(bureau, name="Villa Une", team=[subcontractor])


@pytest.fixture
def other(bureau, technicien):
    return Place(bureau, name="Villa Trois", team=[technicien])


def test_his_worksite_opens(subcontractor_client, mine):
    for name, url in mine.reads().items():
        assert subcontractor_client.get(url).status_code == 200, name


def test_another_worksite_answers_403_everywhere(subcontractor_client, mine, other):
    for name, url in other.reads().items():
        response = subcontractor_client.get(url)
        assert response.status_code == 403, name
        assert "Villa Trois" not in response.content.decode(), name
    for name, url in other.removals().items():
        assert subcontractor_client.post(url).status_code == 403, name
    assert Photo.objects.get(pk=other.photo.pk).removed_at is None


def test_absent_objects_answer_403(subcontractor_client, mine):
    absent = {
        **mine.reads(photo=ABSENT, document=ABSENT, step=ABSENT),
        **mine.removals(photo=ABSENT, observation=ABSENT),
    }
    for name in ("photo", "photo_thumb", "document_file", "step_announce"):
        assert subcontractor_client.get(absent[name]).status_code == 403, name
    for name in ("photo_remove", "observation_remove"):
        assert subcontractor_client.post(absent[name]).status_code == 403, name
    unknown = reverse("worksites:detail", args=["CH-2099-999"])
    assert subcontractor_client.get(unknown).status_code == 403


def test_a_cancelled_worksite_or_a_removed_step_closes_it(
    subcontractor_client, bureau, subcontractor, mine
):
    worksite_services.cancel(mine.site, actor=bureau)
    for name, url in mine.reads().items():
        assert subcontractor_client.get(url).status_code == 403, name
    worksite_services.restore(mine.site, actor=bureau)
    assert subcontractor_client.get(mine.reads()["detail"]).status_code == 200
    worksite_services.remove_step(mine.step, actor=bureau)
    for name, url in mine.reads().items():
        assert subcontractor_client.get(url).status_code == 403, name


def test_hidden_or_priced_documents_are_refused_and_never_counted(
    subcontractor_client, bureau, mine
):
    hidden = add_plan(mine.site, bureau, visible=False, name="plan-bureau.pdf")
    priced = add_plan(mine.site, bureau, prices=True, visible=False, name="plan-prix.pdf")
    for document in (hidden, priced):
        url = reverse("worksites:document_file", args=[mine.site.number, document.pk])
        assert subcontractor_client.get(url).status_code == 403, document.original_name
    page = subcontractor_client.get(mine.reads()["detail"] + "?onglet=plans").content.decode()
    assert "Plans (1)" in page
    assert "plan-bureau" not in page and "plan-prix" not in page


def test_others_keep_their_answers(login_client, bureau, technicien_b, mine):
    outsider, office = login_client(technicien_b), login_client(bureau)
    reads = mine.reads()
    announce = reads.pop("step_announce")
    send = reads.pop("document_send")
    for name, url in reads.items():
        assert outsider.get(url).status_code == 404, name
        assert office.get(url).status_code == 200, name
    assert outsider.get(announce).status_code == 403
    assert office.get(announce).status_code == 403
    assert outsider.get(send).status_code == 404
    assert office.get(send)["Location"] == reverse(
        "worksites:document_add", args=[mine.site.number]
    )
