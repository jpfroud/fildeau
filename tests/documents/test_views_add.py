"""Page « Ajouter un document » (lot F8 ; contracts/routes.md `documents:add`, US1).

Bureau seulement (403 au technicien en GET et en POST) ; rattachement prérempli depuis une
fiche, choisi parmi les choix proposés ; un refus garde le formulaire, rien n'est rangé.
"""

import pytest
from django.urls import reverse
from django.utils.html import escape

from apps.core.office_files import DOCUMENT_MAX_SIZE
from apps.core.video import VIDEO_MAX_SIZE
from apps.documents import targets, views
from apps.documents.models import Document
from tests import factories, videos
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db
URL = reverse("documents:add")


def _post(client, query="", **data):
    data.setdefault("fichiers", [test_files.pdf("a.pdf"), test_files.pdf("b.pdf")])
    data.setdefault("visibilite", "bureau")
    return client.post(f"{URL}{query}", data)


def _choices(response) -> list[str]:
    form = response.context["form"]
    return [value for value, _ in form.fields["rattachement"].choices]


def test_the_technician_is_refused_in_get_and_post(field, media):
    assert field.get(URL).status_code == 403
    response = _post(field, rattachement="entreprise")
    assert response.status_code == 403
    assert not Document.objects.exists()


def test_from_the_rubric_company_or_a_search(office):
    response = office.get(URL)
    assert response.status_code == 200
    assert _choices(response) == ["entreprise", "recherche"]
    page = response.content.decode()
    assert response.context["form"]["rattachement"].value() == "entreprise"
    assert 'name="recherche"' in page
    assert 'enctype="multipart/form-data"' in page
    assert "documents/upload.js" in page


def test_the_page_gives_the_limit_of_each_file_to_the_script(office):
    """Constat R52-1 : une vidéo de plus de 50 Mo, un autre fichier de plus de 20 Mo, dits dès
    leur choix, avant l'envoi ; le serveur refait le contrôle."""
    page = office.get(URL).content.decode()
    assert f'data-max-video="{VIDEO_MAX_SIZE}"' in page
    assert f'data-max-file="{DOCUMENT_MAX_SIZE}"' in page


def test_from_a_building_the_building_is_already_chosen(office):
    building = factories.building()
    response = office.get(URL, {"immeuble": building.pk})
    assert _choices(response) == [f"immeuble-{building.pk}"]
    assert 'name="recherche"' not in response.content.decode()


def test_from_a_place_the_place_and_its_building(office):
    location = factories.location()
    response = office.get(URL, {"lieu": location.pk})
    assert _choices(response) == [f"lieu-{location.pk}", f"immeuble-{location.building_id}"]


def test_from_an_intervention_itself_its_place_and_its_building(office, bureau):
    intervention = factories.intervention(bureau)
    response = office.get(URL, {"intervention": intervention.number})
    location = intervention.location
    assert _choices(response) == [
        f"intervention-{intervention.pk}",
        f"lieu-{location.pk}",
        f"immeuble-{location.building_id}",
    ]


def test_from_a_worksite_only_its_building(office, bureau):
    """D-289 : les plans et documents d'un chantier restent dans le chantier."""
    site = make.worksite(bureau)
    response = office.get(URL, {"chantier": site.number})
    assert _choices(response) == [f"immeuble-{site.building_id}"]


@pytest.mark.parametrize("origin", ["immeuble", "chantier"])
def test_a_single_place_is_a_sentence_not_a_lone_round(office, bureau, media, origin):
    """A-F24, point 17 de f4 dans « décidé contre fait » : depuis une fiche qui n'offre qu'un
    rattachement (un immeuble, ou l'immeuble d'un chantier), une phrase le dit au lieu d'un seul
    rond déjà coché ; la valeur part quand même et le serveur la contrôle comme un choix."""
    site = make.worksite(bureau)
    building = site.building
    query = {"immeuble": building.pk} if origin == "immeuble" else {"chantier": site.number}
    page = office.get(URL, query).content.decode()
    key = f"immeuble-{building.pk}"
    assert f'<input type="hidden" name="rattachement" value="{key}"' in page
    assert 'type="radio" name="rattachement"' not in page
    assert f"Rattaché à : <strong>{escape(targets.label(building))}</strong>" in page
    several = office.get(URL, {"lieu": factories.location().pk}).content.decode()
    assert 'type="radio" name="rattachement"' in several and "Rattaché à : <strong>" not in several
    response = _post(office, f"?immeuble={building.pk}", rattachement=key)
    assert response.status_code == 302
    assert Document.objects.filter(building=building).count() == 2


@pytest.mark.parametrize(
    "query",
    [
        {"immeuble": "999999"},
        {"immeuble": "abc"},
        {"immeuble": "9" * 30},
        {"immeuble": "²"},
        {"lieu": "³"},
        {"lieu": "999999"},
        {"intervention": "2026-9999"},
        {"chantier": "C-2026-999"},
    ],
)
def test_an_unknown_object_is_404(office, query):
    assert office.get(URL, query).status_code == 404


def test_two_pdfs_from_a_building_go_back_to_it(office, bureau, media):
    building = factories.building()
    response = _post(office, f"?immeuble={building.pk}", rattachement=f"immeuble-{building.pk}")
    assert response.status_code == 302
    assert response["Location"] == reverse("directory:building", args=[building.pk])
    documents = Document.objects.all()
    assert {document.building for document in documents} == {building}
    assert {document.uploaded_by for document in documents} == {bureau}
    assert not any(document.team_visible for document in documents)
    follow = office.get(response["Location"])
    assert "2 documents ajoutés." in follow.content.decode()


def test_an_intervention_by_its_number_from_the_rubric(office, bureau, media):
    intervention = factories.intervention(bureau)
    response = _post(
        office,
        rattachement="recherche",
        recherche=f" {intervention.number} ",
        fichiers=[videos.upload(videos.mp4(), "visite.mp4")],
        libelle="Visite du local",
    )
    assert response.status_code == 302
    assert response["Location"] == reverse("documents:list")
    (document,) = Document.objects.all()
    assert document.intervention == intervention
    assert document.title == "Visite du local"
    assert document.nature == "video"


def test_an_unknown_number_keeps_the_rest_of_the_form(office, media):
    response = _post(
        office, rattachement="recherche", recherche="2026-9999", libelle="Libellé gardé"
    )
    assert response.status_code == 200
    page = response.content.decode()
    assert "Aucune intervention, aucun chantier ni immeuble trouvé" in page
    assert 'value="2026-9999"' in page
    assert 'value="Libellé gardé"' in page
    assert "Rien n'est rangé" in page
    assert not Document.objects.exists()


def test_prices_with_the_team_are_refused_and_the_form_kept(office, media):
    response = _post(
        office, rattachement="entreprise", visibilite="equipe", prix="on", libelle="Devis"
    )
    assert response.status_code == 200
    page = response.content.decode()
    assert "reste au bureau" in page
    assert 'value="Devis"' in page
    assert not Document.objects.exists()


def test_a_choice_that_was_not_offered_is_refused(office, media):
    building = factories.building()
    other = factories.building()
    response = _post(office, f"?immeuble={building.pk}", rattachement=f"immeuble-{other.pk}")
    assert response.status_code == 200
    assert not Document.objects.exists()
    # Le rattachement caché d'une fiche (A-F24) : son refus reste écrit sur la page.
    assert (
        "Rattaché à" in response.content.decode()
        and response.context["form"].errors["rattachement"]
    )
    response = _post(office, rattachement=f"immeuble-{other.pk}")
    assert response.status_code == 200
    assert not Document.objects.exists()


def test_refusals_of_the_service_show_on_their_field(office, media):
    response = _post(
        office,
        rattachement="entreprise",
        plan="on",
        fichiers=[videos.upload(videos.mp4(), "visite.mp4")],
    )
    assert response.status_code == 200
    assert "jamais un plan" in response.context["form"].errors["plan"][0]
    response = _post(office, rattachement="entreprise", fichiers=[])
    assert "Choisissez au moins un fichier." in response.content.decode()
    heic = videos.upload(b"\x00\x00\x00\x18ftypheic" + b"\x00" * 40, "photo.heic", "image/heic")
    response = _post(office, rattachement="entreprise", fichiers=[test_files.pdf(), heic])
    assert "photo HEIC" in response.context["form"].errors["fichiers"][0]
    assert not Document.objects.exists()


def test_the_add_page_works_outside_the_request_transaction():
    """Le service ouvre sa propre transaction et efface les fichiers si elle échoue (D-065)."""
    assert "default" in views.add._non_atomic_requests
