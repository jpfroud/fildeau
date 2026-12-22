"""Entreprises dans le Répertoire (spec 018, T024 ; FR-006, US8, D-305).

Fiche d'une entreprise avec le bloc « Sous-traitants » fourni par l'app du dessus (le
Répertoire ne nomme aucune de ses routes : tests/test_boundaries.py), modification par
``Company.update_from`` (nom d'une autre entreprise refusé, journal), groupe « Entreprises »
de la recherche du Répertoire, adresses mal formées, droits, libellé piégé. Données fictives.
"""

import html
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import COMPANY_NAME_TAKEN, Company
from apps.core.models import AuditEntry
from tests import factories

pytestmark = pytest.mark.django_db

TRAP = "<b>Piège</b>"


def record_url(company) -> str:
    return f"/repertoire/entreprises/{company.pk}/"


def edit_url(company) -> str:
    return f"/repertoire/entreprises/{company.pk}/modifier/"


def text(response) -> str:
    return html.unescape(response.content.decode())


def form_data(**changes) -> dict:
    data = {
        "nom": "Sanitaire Exemple SA",
        "metier": "Sanitaire",
        "telephone": "000 000 00 02",
        "email": "contact@example.test",
        "adresse": "Chemin des Essais 4, 0000 Testville",
        "remarques": "Clés à la loge.",
    }
    data.update(changes)
    return data


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def test_the_record_lists_its_subcontractors_and_offers_to_add_one(office, firm, subcontractor):
    firm.phone, firm.address, firm.notes = "000 000 00 03", "Rue Fictive 1", "Accès par la cour."
    firm.save()
    ended = factories.subcontractor(
        firm, first_name="Noa", last_name="Termine", ends_on=timezone.localdate() - timedelta(1)
    )
    page = text(office.get(record_url(firm)))
    for wanted in (
        firm.name,
        "Sanitaire",
        "000 000 00 03",
        "Rue Fictive 1",
        "Accès par la cour.",
        "Sous-traitants",
        f'href="/chantiers/sous-traitants/{subcontractor.pk}/"',
        "Sam Exemple",
        f"Actif jusqu'au {subcontractor.access_ends_on:%d.%m.%Y}",
        f'href="/chantiers/sous-traitants/{ended.pk}/"',
        f"Accès terminé le {ended.access_ends_on:%d.%m.%Y}",
        f'href="/chantiers/sous-traitants/nouveau/?entreprise={firm.pk}"',
        "Ajouter un sous-traitant",
        f'href="{edit_url(firm)}"',
    ):
        assert wanted in page, wanted


def test_a_company_without_subcontractor_says_so(office, bureau):
    lonely = factories.company(bureau, name="Peinture Essai", trade="Peinture")
    assert "Aucun sous-traitant pour l'instant." in text(office.get(record_url(lonely)))


def test_the_office_edits_a_company_and_the_journal_keeps_the_fields(office, bureau, firm):
    response = office.post(edit_url(firm), form_data(nom="Sanitaire Exemple Sàrl"))
    assert response.status_code == 302 and response.url == record_url(firm)
    firm.refresh_from_db()
    assert (firm.name, firm.phone, firm.email) == (
        "Sanitaire Exemple Sàrl",
        "000 000 00 02",
        "contact@example.test",
    )
    assert (firm.address, firm.notes) == ("Chemin des Essais 4, 0000 Testville", "Clés à la loge.")
    entry = AuditEntry.objects.get(action="company.update")
    assert entry.actor == bureau and entry.object_id == str(firm.pk)
    assert set(entry.field.split(", ")) == {"name", "phone", "email", "address", "notes"}


def test_the_name_of_another_company_is_refused(office, bureau, firm):
    factories.company(bureau, name="Carrelage Évian Essai", trade="Carrelage")
    response = office.post(edit_url(firm), form_data(nom="  carrelage  EVIAN essai "))
    assert response.status_code == 200
    assert COMPANY_NAME_TAKEN in text(response)
    firm.refresh_from_db()
    assert firm.name == "Sanitaire Exemple SA" and firm.phone == ""
    assert not AuditEntry.objects.filter(action="company.update").exists()


def test_the_notes_hold_one_thousand_characters_at_most(office, firm):
    assert office.post(edit_url(firm), form_data(remarques="r" * 1001)).status_code == 200
    firm.refresh_from_db()
    assert firm.notes == ""
    assert office.post(edit_url(firm), form_data(remarques="r" * 1000)).status_code == 302


def test_an_email_longer_than_the_column_is_refused(office, firm):
    """Le validateur de Django admet 320 caractères, la colonne 254 : refus, pas d'erreur."""
    long_email = "a" * 290 + "@example.test"
    assert office.post(edit_url(firm), form_data(email=long_email)).status_code == 200
    firm.refresh_from_db()
    assert firm.email == ""


def test_the_directory_search_finds_companies_by_name_or_trade(office, bureau, firm):
    tiles = factories.company(bureau, name="Évian Carrelage Essai", trade="Carrelage fin")
    for typed, found, missing in (
        ("carrel", tiles, firm),
        ("EVIAN", tiles, firm),
        ("sanit", firm, tiles),
        ("fin", tiles, firm),
        ("exemple sa", firm, tiles),
    ):
        page = text(office.get("/repertoire/", {"q": typed}))
        assert "Entreprises" in page, typed
        assert f'href="{record_url(found)}"' in page, typed
        assert f'href="{record_url(missing)}"' not in page, typed
    page = text(office.get("/repertoire/", {"q": "arrel"}))  # milieu d'un mot
    assert "Aucune entreprise" not in page and "Entreprises sous-traitantes (" not in page
    assert "Aucun résultat pour « arrel »" in page


@pytest.mark.parametrize("pk", ["²", "٣", "abc", "9" * 40, "999999"])
def test_odd_or_absent_company_numbers_are_not_found(office, pk):
    assert office.get(f"/repertoire/entreprises/{pk}/").status_code == 404
    assert office.get(f"/repertoire/entreprises/{pk}/modifier/").status_code == 404


@pytest.mark.parametrize("viewer", ["technicien", "subcontractor"])
def test_field_and_subcontractors_are_forbidden(request, login_client, firm, viewer):
    client = login_client(request.getfixturevalue(viewer))
    for url in (record_url(firm), edit_url(firm)):
        assert client.get(url).status_code == 403, url
        assert client.post(url, form_data(nom="Pris")).status_code in (403, 405), url
    firm.refresh_from_db()
    assert firm.name == "Sanitaire Exemple SA"


def test_trapped_labels_are_shown_as_text(office, bureau):
    trapped = factories.company(bureau, name=TRAP, trade=TRAP, notes=TRAP, address=TRAP)
    factories.subcontractor(trapped, first_name=TRAP)
    for url in (record_url(trapped), edit_url(trapped)):
        raw = office.get(url).content.decode()
        assert TRAP not in raw, url
        assert "&lt;b&gt;Piège&lt;/b&gt;" in raw, url
    raw = office.get("/repertoire/", {"q": "piege"}).content.decode()
    assert TRAP not in raw and "&lt;b&gt;Piège&lt;/b&gt;" in raw


def test_a_company_is_never_deleted_by_these_pages(office, firm):
    office.post(edit_url(firm), form_data(nom=""))
    assert Company.objects.filter(pk=firm.pk).exists()
