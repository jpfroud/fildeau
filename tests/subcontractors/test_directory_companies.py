"""Entreprises dans le Répertoire (spec 018, T024 ; FR-006, US8, D-305).

Fiche d'une entreprise avec le bloc « Sous-traitants » fourni par l'app du dessus (le
Répertoire ne nomme aucune de ses routes : tests/test_boundaries.py), modification par
``Company.update_from`` (nom d'une autre entreprise refusé, journal), groupe « Entreprises »
de la recherche du Répertoire, adresses mal formées, droits, libellé piégé. Données fictives.
"""

import html
import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import COMPANY_NAME_TAKEN, Company
from apps.core.models import AuditEntry
from apps.directory.forms import CompanyForm, RequesterForm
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


def test_a_company_without_contact_details_says_so(office, bureau):
    """Relecture iOS R-109 (D-539) : ni « Téléphone : — », ni « E-mail : — », ni « Adresse : — »,
    mais la phrase de la fiche d'un client ou d'une régie ; le métier manquant aussi. Un seul lien
    les ajoute : « Modifier », juste dessous (D-615)."""
    lonely = factories.company(bureau, name="Peinture Essai", trade="")
    page = text(office.get(record_url(lonely)))
    link = f'<a class="button secondary i-edit" href="{edit_url(lonely)}">Modifier</a>'
    cards = page[page.index('id="company-trade"') : page.index(link)]
    assert "<p>Aucune coordonnée.</p>" in cards and "<p>Aucun métier noté.</p>" in cards
    assert "—" not in cards and "<a " not in cards
    assert page.count(f'href="{edit_url(lonely)}"') == 1


def test_a_company_record_is_built_like_a_client_record(office, firm, bureau):
    """D-615 : le nom en titre et la sorte dessous, sans carte qui répète le nom, puis les cartes
    et « Modifier » : la fiche d'un client ou d'une régie et celle d'une entreprise se lisent de la
    même façon."""
    agency = factories.requester("Régie Construite")
    for url, name, kind in (
        (record_url(firm), firm.name, "Entreprise"),
        (reverse("directory:requester", args=[agency.pk]), agency.name, "Régie"),
    ):
        page = text(office.get(url))
        heading, date = page.index(f">{name}</h1>"), page.index(f'requester-kind">{kind}</p>')
        assert (
            heading < date < page.index('<div class="sheet-cards">') < page.index(">Modifier</a>")
        )
        assert f">{name}</h2>" not in page, url


def test_the_record_puts_its_cards_side_by_side(office, firm):
    """Relecture iPad R-123 (D-539, décision 13) : dès 768 px, les cartes de la fiche vont par
    deux ; leur boîte (sheet-cards) les tient, au téléphone l'une sous l'autre."""
    page = text(office.get(record_url(firm)))
    cards = page[page.index('<div class="sheet-cards">') :]
    assert cards.index('id="company-trade"') < cards.index('id="company-contact"')


def test_the_twin_forms_share_remarks_and_a_multiline_address(office, firm):
    """Relecture iPad R-128 (D-539) : « Remarques » et la même adresse de plusieurs lignes pour
    une entreprise et pour un client ou une régie."""
    company_form = office.get(edit_url(firm)).content.decode()
    requester = factories.requester()
    requester_form = office.get(
        reverse("directory:requester_update", args=[requester.pk])
    ).content.decode()
    assert re.search(r'<textarea name="adresse" cols="40" rows="3"', company_form)
    assert re.search(r'<textarea name="address" cols="40" rows="3"', requester_form)
    assert re.search(r'for="id_remarques"[^>]*>Remarques', company_form)
    assert re.search(r'for="id_notes"[^>]*>Remarques', requester_form)
    assert ">Notes" not in requester_form
    # Rendus champ par champ (R-122) : un champ oublié dans le gabarit serait enregistré vide.
    for form_class, page in ((CompanyForm, company_form), (RequesterForm, requester_form)):
        for name in form_class.base_fields:
            assert page.count(f'name="{name}"') == 1, (form_class.__name__, name)


def test_a_multiline_company_address_keeps_its_lines(office, bureau):
    lonely = factories.company(
        bureau, name="Peinture Essai", address="Rue Fictive 1\n0000 Testville"
    )
    assert "Rue Fictive 1<br>0000 Testville" in text(office.get(record_url(lonely)))
