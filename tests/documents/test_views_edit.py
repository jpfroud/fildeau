"""Pages « Modifier » et « Retirer » d'un document (lot F8 ; contracts/routes.md, US6, T034).

Bureau seulement : 403 au technicien, que le document existe ou non ; document retiré : 404
en GET ; deux retraits : message « Ce document était déjà retiré », rien d'autre.
"""

import pytest
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.documents import services
from apps.documents.models import Document
from tests import factories
from tests.seen import opened, second_one_is_told
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture
def mine(bureau, technicien):
    return factories.planned(bureau, [technicien], make.today())


def test_the_worker_is_refused_whether_the_document_exists_or_not(field, bureau, mine):
    document = factories.document(bureau, intervention=mine, team_visible=True)
    for pk in (document.pk, 999_999):
        for name in ("documents:edit", "documents:remove"):
            url = reverse(name, args=[pk])
            assert field.get(url).status_code == 403
            assert field.post(url).status_code == 403
    document.refresh_from_db()
    assert not document.is_removed


def test_the_edit_page_proposes_the_target_its_parents_and_the_rubric(office, bureau, mine):
    document = factories.document(bureau, intervention=mine, label="Schéma")
    response = office.get(reverse("documents:edit", args=[document.pk]))
    form = response.context["form"]
    location = mine.location
    assert [key for key, _ in form.fields["rattachement"].choices] == [
        f"intervention-{mine.pk}",
        f"lieu-{location.pk}",
        f"immeuble-{location.building_id}",
        "entreprise",
        "recherche",
    ]
    assert form["rattachement"].value() == f"intervention-{mine.pk}"
    assert form["libelle"].value() == "Schéma"
    page = response.content.decode()
    assert "Modifier « Schéma »" in page
    assert 'type="file"' not in page


def test_moving_a_document_to_its_building_and_showing_it(office, bureau, mine):
    document = factories.document(bureau, intervention=mine)
    building = mine.location.building
    response = office.post(
        reverse("documents:edit", args=[document.pk]),
        {"rattachement": f"immeuble-{building.pk}", "visibilite": "equipe"},
    )
    assert response.status_code == 302
    assert response["Location"] == reverse("documents:detail", args=[document.pk])
    document.refresh_from_db()
    assert (document.building, document.intervention, document.team_visible) == (
        building,
        None,
        True,
    )


def test_moving_to_another_intervention_by_its_number(office, bureau, mine):
    other = factories.intervention(bureau)
    document = factories.document(bureau, intervention=mine)
    office.post(
        reverse("documents:edit", args=[document.pk]),
        {"rattachement": "recherche", "recherche": other.number, "visibilite": "bureau"},
    )
    document.refresh_from_db()
    assert document.intervention == other


def test_prices_with_the_team_keep_the_form(office, bureau):
    document = factories.document(bureau)
    response = office.post(
        reverse("documents:edit", args=[document.pk]),
        {"rattachement": "entreprise", "visibilite": "equipe", "prix": "on", "libelle": "Devis"},
    )
    assert response.status_code == 200
    assert "reste au bureau" in response.content.decode()
    document.refresh_from_db()
    assert (document.label, document.team_visible) == ("", False)


def test_a_video_has_no_plan_box(office, bureau):
    from tests import videos

    clip = factories.document(
        bureau, name="essai.mp4", content=videos.mp4(), content_type="video/mp4"
    )
    response = office.get(reverse("documents:edit", args=[clip.pk]))
    assert "plan" not in response.context["form"].fields


def test_removal_asks_then_removes(office, bureau):
    document = factories.document(bureau, label="Vieux plan")
    url = reverse("documents:remove", args=[document.pk])
    confirm = office.get(url)
    assert confirm.status_code == 200
    assert "Retirer « Vieux plan » ?" in confirm.content.decode()
    response = office.post(url)
    assert response["Location"] == reverse("documents:list")
    assert "Document retiré." in office.get(response["Location"]).content.decode()
    assert Document.objects.get(pk=document.pk).is_removed


def test_a_removed_document_is_404_in_get_and_a_message_in_post(office, bureau):
    document = factories.document(bureau)
    services.remove(document, actor=bureau)
    for name in ("documents:edit", "documents:remove", "documents:detail"):
        assert office.get(reverse(name, args=[document.pk])).status_code == 404
    response = office.post(reverse("documents:remove", args=[document.pk]), follow=True)
    assert "Ce document était déjà retiré." in response.content.decode()
    assert office.post(reverse("documents:remove", args=[999_999])).status_code == 404


def test_two_people_edit_the_same_document(login_client, bureau, direction, mine):
    """D-661 : la première remet le document au bureau ; la seconde, page ouverte avant, corrige le
    titre : avertie, elle ne le remontre pas à l'équipe sans le savoir."""
    document = factories.document(bureau, intervention=mine, label="Schéma", team_visible=True)
    second_one_is_told(
        login_client(bureau),
        login_client(direction),
        reverse("documents:edit", args=[document.pk]),
        change={"visibilite": "bureau"},
        other={"libelle": "Schéma corrigé"},
        label="Visibilité",
    )
    document.refresh_from_db()
    assert (document.team_visible, document.label) == (False, "Schéma")


def test_saving_a_document_without_a_change_says_so(office, bureau, mine):
    document = factories.document(bureau, intervention=mine, label="Schéma")
    url = reverse("documents:edit", args=[document.pk])
    response = office.post(url, opened(office, url), follow=True)
    assert '<li class="message info">Aucune modification.</li>' in response.content.decode()
    assert not AuditEntry.objects.filter(action="document.update").exists()
