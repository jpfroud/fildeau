"""« Rattaché à » en tapant (recette du 22.12.2026, R52-1 et R52-2, D-692).

« Ajouter un document » trouve une intervention, un chantier ou un immeuble par un numéro, une rue
ou un nom, dans n'importe quel ordre, comme « Nouvelle intervention ». Bureau seulement. Un
document pour un chantier se range dans le chantier (D-289), sans quitter la page.
"""

import re

import pytest
from django.urls import reverse
from django.utils.html import escape

from apps.documents import places, services, targets
from apps.documents.models import Document
from apps.worksites import services as worksite_services
from apps.worksites.models import Document as SiteDocument
from apps.worksites.models import DocumentKind
from tests import factories, videos
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db
ADD = reverse("documents:add")
SUGGEST = reverse("documents:suggest")
CHOOSE = reverse("documents:choose")


@pytest.fixture
def building():
    agency = factories.requester(name="Régie du Modèle SA")
    return factories.building(
        street="Chemin des Tilleuls", number="12", city="Onex", managing_agency=agency
    )


@pytest.fixture
def job(bureau, building):
    return factories.intervention(
        bureau,
        requester_=factories.requester(name="Dupont Fictif", kind="particulier"),
        location_=factories.location(building),
        subject="Contrôle de la colonne d'eau",
    )


@pytest.fixture
def site(bureau):
    return make.worksite(bureau, name="Villa des Glycines")


def _post(client, query="", **data):
    data.setdefault("fichiers", [test_files.pdf("a.pdf")])
    data.setdefault("visibilite", "bureau")
    return client.post(f"{ADD}{query}", data)


def _keys(typed, user, **options) -> list[str]:
    return [item.key for item in places.suggestions(user, typed, **options).items]


# Les droits -----------------------------------------------------------------------------------


@pytest.mark.parametrize("url", [SUGGEST, CHOOSE])
def test_the_worker_never_gets_the_typing_aid(field, building, url):
    """L'aide lit les demandeurs et les régies : réservée au bureau et à la Direction."""
    typed = {"recherche": "tilleuls", "cle": f"immeuble-{building.pk}"}
    response = field.get(url, typed)
    assert response.status_code == 403
    assert "Tilleuls" not in response.content.decode()
    assert field.post(url, typed).status_code == 403


@pytest.mark.parametrize("url", [SUGGEST, CHOOSE])
def test_a_subcontractor_never_gets_the_typing_aid(login_client, bureau, building, url):
    firm = factories.company(bureau)
    client = login_client(factories.subcontractor(firm))
    response = client.get(url, {"recherche": "tilleuls", "cle": f"immeuble-{building.pk}"})
    assert response.status_code in (302, 403)
    assert "Tilleuls" not in response.content.decode()


def test_the_direction_and_the_office_get_it(office, login_client, direction, building):
    for client in (office, login_client(direction)):
        page = client.get(SUGGEST, {"recherche": "tilleuls"}).content.decode()
        assert "Chemin des Tilleuls 12" in page
        assert client.post(SUGGEST, {"recherche": "tilleuls"}).status_code == 405


# Ce que la frappe trouve ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "typed", ["tilleuls 12", "12 tilleuls", "ch. des TILLEULS", "onex tilleuls", "modele onex"]
)
def test_a_building_by_its_street_in_any_order(bureau, building, typed):
    assert f"immeuble-{building.pk}" in _keys(typed, bureau)


@pytest.mark.parametrize(
    "typed", ["{number}", "dupont", "dupont tilleuls", "tilleuls 12 dupont", "colonne dupont"]
)
def test_an_intervention_by_its_number_street_or_name_together(bureau, job, typed):
    """Les mots se cherchent un à un, partout : le nom et la rue ensemble trouvent le travail."""
    assert f"intervention-{job.pk}" in _keys(typed.format(number=job.number), bureau)


@pytest.mark.parametrize(
    "typed", ["{number}", "glycines", "essais glycines", "regie glycines", "{street} {house}"]
)
def test_a_worksite_by_its_number_name_address_or_client(bureau, site, typed):
    text = typed.format(number=site.number, street=site.building.street, house=site.building.number)
    assert f"chantier-{site.pk}" in _keys(text, bureau)


def test_every_word_counts(bureau, building, job, site):
    assert _keys("tilleuls inexistant", bureau) == []
    assert _keys("t", bureau) == []
    assert _keys("", bureau) == []


def test_the_list_says_what_each_line_is(office, building, job, site):
    page = office.get(SUGGEST, {"recherche": "tilleuls"}).content.decode()
    assert page.count("<li>") == 2
    assert "Chemin des Tilleuls 12, 1000 Onex" in page
    assert "Immeuble" in page and "Régie du Modèle SA" in page
    assert job.number in page and escape("Contrôle de la colonne d'eau") in page
    page = office.get(SUGGEST, {"recherche": "glycines"}).content.decode()
    assert site.number in page and "Villa des Glycines" in page and "Chantier" in page


def test_eight_lines_at_most_and_the_list_says_it_stops(office, bureau, building):
    """Chaque sorte garde sa place : dix interventions à la même rue ne cachent pas l'immeuble."""
    place = factories.location(building, designation="B")
    for _ in range(10):
        factories.intervention(bureau, location_=place)
    found = places.suggestions(bureau, "tilleuls")
    assert len(found.items) == places.SHOWN == 8
    assert found.more
    assert found.items[0].key == f"immeuble-{building.pk}"
    page = office.get(SUGGEST, {"recherche": "tilleuls"}).content.decode()
    assert "Précisez votre recherche : seuls les 8 premiers résultats sont montrés." in page


def test_an_unknown_text_says_so(office):
    page = office.get(SUGGEST, {"recherche": "inconnue"}).content.decode()
    assert "Aucune intervention, aucun chantier ni immeuble trouvé" in page
    assert "suggestion-list" not in page
    assert office.get(SUGGEST, {"recherche": "x"}).content.decode().strip() == ""


# Le choix ----------------------------------------------------------------------------------------


def test_a_touched_line_is_kept_and_can_be_changed(office, building, job, site):
    for key, text in (
        (f"immeuble-{building.pk}", "Chemin des Tilleuls 12, 1000 Onex"),
        (f"intervention-{job.pk}", job.number),
        (f"chantier-{site.pk}", "Villa des Glycines"),
    ):
        page = office.get(CHOOSE, {"cle": key}).content.decode()
        assert f'<input type="hidden" name="choix" value="{key}">' in page
        assert text in page and "Changer" in page
        assert 'name="recherche"' not in page
    again = office.get(CHOOSE).content.decode()
    assert 'name="recherche"' in again and 'name="choix"' not in again


@pytest.mark.parametrize("key", ["immeuble-999999", "chantier-x", "entreprise", "", "immeuble-²"])
def test_a_choice_that_does_not_exist_gives_the_field_back(office, key):
    page = office.get(CHOOSE, {"cle": key}).content.decode()
    assert 'name="recherche"' in page and 'name="choix"' not in page


def test_the_page_checks_the_typed_text_before_the_files_leave(office, building, job):
    """Un refus efface les fichiers choisis (le navigateur ne les rend pas) : la page demande
    d'abord si le texte tapé désigne un seul endroit (``place.js``)."""
    page = office.get(CHOOSE, {"recherche": job.number}).content.decode()
    assert f'name="choix" value="intervention-{job.pk}"' in page
    page = office.get(CHOOSE, {"recherche": "tilleuls"}).content.decode()
    assert "Touchez la bonne ligne de la liste." in page
    assert 'value="tilleuls"' in page and f"immeuble-{building.pk}" in page
    assert 'name="choix"' not in page


# L'ajout ------------------------------------------------------------------------------------------


def test_the_page_offers_the_company_or_a_search(office):
    page = office.get(ADD).content.decode()
    assert "Notre entreprise" in page
    assert "Intervention, chantier ou immeuble" in page
    assert "Numéro, rue ou nom" in page
    # On ne renvoie plus la personne vers une autre page (« on tourne en rond », R52-1).
    assert "depuis la fiche du chantier" not in page


def test_a_document_goes_to_the_chosen_building(office, building, media):
    response = _post(office, rattachement="recherche", choix=f"immeuble-{building.pk}")
    assert response.status_code == 302
    assert Document.objects.get().building == building


def test_a_document_goes_to_the_chosen_intervention(office, job, media):
    response = _post(office, rattachement="recherche", choix=f"intervention-{job.pk}")
    assert response.status_code == 302
    assert Document.objects.get().intervention == job


def test_a_document_for_a_worksite_is_kept_in_the_worksite(office, bureau, site, media):
    """D-289 : un document de chantier vit dans le chantier, avec ses droits ; la rubrique y range
    sans changer de page, avec les mêmes choix (plan, titre, prix, qui le voit)."""
    response = _post(
        office,
        rattachement="recherche",
        choix=f"chantier-{site.pk}",
        plan="on",
        libelle="Plan du sous-sol",
        visibilite="equipe",
    )
    assert response.status_code == 302
    assert response["Location"] == reverse("documents:list")
    assert not Document.objects.exists()
    kept = SiteDocument.objects.get()
    assert (kept.worksite, kept.kind, kept.label) == (site, DocumentKind.PLAN, "Plan du sous-sol")
    assert (kept.team_visible, kept.has_prices, kept.uploaded_by) == (True, False, bureau)


def test_a_cancelled_worksite_is_refused_in_words(office, bureau, site, media):
    worksite_services.cancel(site, actor=bureau)
    response = _post(office, rattachement="recherche", choix=f"chantier-{site.pk}")
    assert response.status_code == 200
    assert "Ce chantier est annulé" in str(response.context["form"].errors["recherche"])
    assert not SiteDocument.objects.exists()


@pytest.mark.parametrize("spaces", ["{}", "  {} "])
def test_an_exact_number_is_enough_without_touching_a_line(office, job, site, media, spaces):
    typed = spaces.format(job.number)
    assert _post(office, rattachement="recherche", recherche=typed).status_code == 302
    assert Document.objects.get().intervention == job
    typed = spaces.format(site.number.lower())
    assert _post(office, rattachement="recherche", recherche=typed).status_code == 302
    assert SiteDocument.objects.get().worksite == site


@pytest.mark.parametrize("typed", ["Chemin des Tilleuls 12", "ch. des tilleuls 12, 1000 Onex"])
def test_a_whole_address_is_the_building(office, building, job, media, typed):
    assert _post(office, rattachement="recherche", recherche=typed).status_code == 302
    assert Document.objects.get().building == building


def test_a_half_typed_place_is_never_guessed(office, building, media):
    """« tilleuls » n'a qu'un immeuble, mais rien n'est deviné : la page montre la ligne à
    toucher, garde le texte et le reste du formulaire."""
    response = _post(office, rattachement="recherche", recherche="tilleuls", libelle="Bail fictif")
    assert response.status_code == 200
    page = response.content.decode()
    assert "Touchez la bonne ligne de la liste." in page
    assert 'value="tilleuls"' in page and 'value="Bail fictif"' in page
    assert f"immeuble-{building.pk}" in page
    assert not Document.objects.exists()


@pytest.mark.parametrize(
    ("typed", "said"),
    [
        ("", "Tapez un numéro, une rue ou un nom, puis touchez la bonne ligne."),
        ("introuvable", "Aucune intervention, aucun chantier ni immeuble trouvé"),
        ("2026-9999", "Aucune intervention, aucun chantier ni immeuble trouvé"),
    ],
)
def test_nothing_chosen_is_refused_in_red(office, media, typed, said):
    response = _post(office, rattachement="recherche", recherche=typed, libelle="Libellé gardé")
    assert response.status_code == 200
    assert said in str(response.context["form"].errors["recherche"])
    page = response.content.decode()
    assert said in page and 'value="Libellé gardé"' in page
    assert re.search(r'class="field[^"]* has-error"', page)
    assert not Document.objects.exists()


@pytest.mark.parametrize("key", ["immeuble-999999", "chantier-999999", "lieu-1", "entreprise", "x"])
def test_a_forged_choice_is_refused(office, media, key):
    response = _post(office, rattachement="recherche", choix=key)
    assert response.status_code == 200
    assert services.TARGET_GONE in response.context["form"].errors["recherche"]
    assert not Document.objects.exists()


def test_a_page_opened_before_the_new_version_still_files(office, job, media):
    """D-071 : la page d'avant envoie « Intervention (n°) » et son numéro."""
    response = _post(office, rattachement="intervention", numero=f" {job.number} ")
    assert response.status_code == 302
    assert Document.objects.get().intervention == job


def test_a_refusal_keeps_the_chosen_place(office, building, media):
    response = _post(
        office,
        rattachement="recherche",
        choix=f"immeuble-{building.pk}",
        fichiers=[videos.upload(b"pas une video", "essai.mp4")],
    )
    assert response.status_code == 200
    page = response.content.decode()
    assert f'name="choix" value="immeuble-{building.pk}"' in page
    assert "Chemin des Tilleuls 12" in page


# Modifier -----------------------------------------------------------------------------------


def test_a_filed_document_moves_to_another_building_by_typing(office, bureau, building, job):
    document = factories.document(bureau)
    url = reverse("documents:edit", args=[document.pk])
    assert "Intervention ou immeuble" in office.get(url).content.decode()
    data = {"visibilite": "bureau", "rattachement": "recherche"}
    assert office.post(url, data | {"choix": f"immeuble-{building.pk}"}).status_code == 302
    document.refresh_from_db()
    assert document.building == building
    assert office.post(url, data | {"recherche": job.number}).status_code == 302
    document.refresh_from_db()
    assert (document.building, document.intervention) == (None, job)


def test_a_filed_document_never_moves_into_a_worksite(office, bureau, site):
    """D-289 : « Modifier » ne propose aucun chantier, et le dit à qui tape son numéro."""
    document = factories.document(bureau)
    url = reverse("documents:edit", args=[document.pk])
    assert "sans=chantier" in office.get(url).content.decode()
    aid = office.get(SUGGEST, {"recherche": "glycines", "sans": "chantier"}).content.decode()
    assert site.number not in aid and "Aucune intervention ni immeuble trouvé" in aid
    for data in ({"recherche": site.number}, {"choix": f"chantier-{site.pk}"}):
        response = office.post(url, {"visibilite": "bureau", "rattachement": "recherche"} | data)
        assert response.status_code == 200
        assert "Un document déjà rangé ne passe pas dans un chantier" in str(
            response.context["form"].errors["recherche"]
        )
    document.refresh_from_db()
    assert targets.key(document.target) == targets.COMPANY
    assert not SiteDocument.objects.exists()
