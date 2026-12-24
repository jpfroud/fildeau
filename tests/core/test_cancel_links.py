"""« Annuler » à droite du bouton principal de chaque formulaire de page (C-F9, D-368, D-409) : il
ramène au même endroit que le retour de l'en-tête, sans rien enregistrer. Données fictives."""

import re

import pytest
from django.urls import reverse
from django.utils import timezone

from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

FORM = re.compile(r"(<form\b[^>]*>)(.*?)</form>", re.S)
CANCEL = re.compile(r'<a class="button secondary" href="([^"]+)"( hx-boost="false")?>Annuler</a>')


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def job(bureau, technicien):
    return factories.planned(bureau, [technicien], timezone.localdate())


def _check(client, url):
    page = client.get(url).content.decode()
    back = re.search(r'<a class="back" href="([^"]+)">', page)
    assert back, url
    found = [
        (tag, form, link) for tag, form in FORM.findall(page) for link in CANCEL.finditer(form)
    ]
    assert found, url
    for tag, form, link in found:
        assert link.group(1) == back.group(1), url
        # Le bouton principal vient d'abord, « Annuler » à sa droite.
        assert 'class="cta' in form[: link.start()], url
        # Un formulaire envoyé par HTMX : « Annuler » y reste un simple lien (R-70).
        assert bool(link.group(2)) == ('hx-boost="true"' in tag), url


def _directory_and_sites(bureau, technicien):
    logement = factories.location()
    site = make.worksite(bureau, team=[technicien])
    make.step(site, bureau, label="Colonnes", team=[technicien])
    return [
        # La correction d'un client ou d'une régie a sa page depuis le lot L5 (C-G7).
        reverse("directory:requester_update", args=[factories.requester().pk]),
        reverse("directory:person_update", args=[factories.person().pk]),  # C-G7, point 12
        reverse("directory:building_update", args=[logement.building.pk]),
        reverse("directory:location_update", args=[logement.pk]),
        reverse("directory:occupant", args=[logement.pk]),
        reverse("directory:company_update", args=[factories.company(bureau).pk]),
        reverse("worksites:photo_add", args=[site.number]),
        reverse("worksites:observation_add", args=[site.number]),
        reverse("worksites:extra_add", args=[site.number]),
        reverse("worksites:deposit_add", args=[site.number]),
        reverse("worksites:document_add", args=[site.number]),
        reverse("chat:create"),
    ]


def test_each_page_form_can_be_left_without_saving(office, bureau, technicien):
    for url in _directory_and_sites(bureau, technicien):
        _check(office, url)


def test_the_office_forms_of_an_intervention_can_be_left(office, job):
    """Formulaires où « Annuler » manquait (relecture sur iPhone, R-70)."""
    for url in (
        reverse("intake:upload"),
        reverse("intake:dismiss", args=[factories.received_order().pk]),
        reverse("interventions:create"),
        reverse("notifications:dispatch", args=[job.number]),
        *(
            reverse(f"interventions:{name}", args=[job.number])
            for name in ("update", "plan", "hours", "material", "report")
        ),
    ):
        _check(office, url)


def test_the_field_forms_can_be_left(login_client, bureau, technicien, job):
    """Saisies du technicien : vers la fiche, ou vers le rapport quand on en vient (D-148)."""
    field = login_client(technicien)
    sheet = reverse("field:detail", args=[job.number])
    report = reverse("field:visit", args=[job.number])
    for name in ("photos", "hours", "material", "report"):
        url = reverse(f"field:{name}", args=[job.number])
        for address, target in ((url, sheet), (f"{url}?retour=fin", report)):
            _check(field, address)
            assert f'href="{target}" hx-boost="false">Annuler</a>' in (
                field.get(address).content.decode()
            )
    site = make.worksite(bureau, team=[technicien])
    make.step(site, bureau, label="Colonnes", team=[technicien])
    _check(field, reverse("worksites:document_send", args=[site.number]))
    _check(field, f"{reverse('stock:take')}?article={factories.article(bureau).pk}")


def test_the_status_page_keeps_the_status_instead(office, job):
    """« Annuler l'intervention » y est un changement d'état : la sortie a un autre nom."""
    page = office.get(reverse("interventions:status", args=[job.number])).content.decode()
    sheet = reverse("interventions:detail", args=[job.number])
    assert f'<a class="button secondary" href="{sheet}">Garder cet état</a>' in page
    assert not CANCEL.search(page)
