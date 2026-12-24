"""Fiches du répertoire : corrections, nouvel occupant, effacement.

FR-023, FR-053, D-024, D-027.
"""

from datetime import date

import pytest
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.directory import services
from apps.directory.models import Building, Occupancy, Person
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def test_new_occupant_from_the_location_page(office, bureau):
    logement = factories.location()
    previous = factories.person(name="Ancien Occupant")
    services.record_occupant(
        location=logement, person=previous, start_date=date(2025, 1, 1), actor=bureau
    )
    url = reverse("directory:occupant", args=[logement.pk])

    assert office.get(url).status_code == 200
    response = office.post(
        url, {"name": "Nouvelle Occupante", "phone": "000 111 22 33", "start_date": "2026-11-01"}
    )

    assert response.status_code == 302
    assert response.url == reverse("directory:location", args=[logement.pk])
    closed = Occupancy.objects.get(person=previous)
    current = Occupancy.objects.get(location=logement, end_date__isnull=True)
    assert closed.end_date == date(2026, 11, 1)
    assert (current.person.name, current.start_date) == ("Nouvelle Occupante", date(2026, 11, 1))


def test_new_occupant_page_names_the_current_occupant(office, bureau):
    # Le « current » du menu (base.html) masquait celui de la vue : « Occupant actuel : , depuis
    # le . » (trouvé le 18.12.2026).
    logement = factories.location()
    previous = factories.person(name="Ancien Occupant")
    services.record_occupant(
        location=logement, person=previous, start_date=date(2025, 1, 1), actor=bureau
    )

    page = office.get(reverse("directory:occupant", args=[logement.pk])).content.decode()

    assert "Occupant actuel : <strong>Ancien Occupant</strong>, depuis le 01.01.2025." in page


def test_new_occupant_page_of_an_empty_logement_names_nobody(office):
    logement = factories.location()

    page = office.get(reverse("directory:occupant", args=[logement.pk])).content.decode()

    assert "Occupant actuel" not in page


def test_new_occupant_arriving_before_the_current_one_is_refused(office, bureau):
    logement = factories.location()
    services.record_occupant(
        location=logement, person=factories.person(), start_date=date(2026, 6, 1), actor=bureau
    )
    response = office.post(
        reverse("directory:occupant", args=[logement.pk]),
        {"name": "Trop Tôt", "phone": "", "start_date": "2026-05-01"},
    )
    assert response.status_code == 200
    assert "date d&#x27;entrée" in response.content.decode()
    assert logement.occupancies.count() == 1


def test_a_common_part_has_no_occupant_page(office):
    common_part = factories.location(kind="partie_commune", designation="Buanderie")
    assert office.get(reverse("directory:occupant", args=[common_part.pk])).status_code == 404


def test_building_address_correction_is_journaled_with_values(office, bureau):
    building = factories.building(street="Rue des Esais", number="4")
    response = office.post(
        reverse("directory:building_update", args=[building.pk]),
        {"street": "Rue des Essais", "number": "4", "postal_code": "1000", "city": "Exempleville"},
    )
    assert response.status_code == 302
    building.refresh_from_db()
    assert building.street == "Rue des Essais"
    entry = AuditEntry.objects.get(action="building.update", field="street")
    assert (entry.old_value, entry.new_value, entry.actor) == (
        "Rue des Esais",
        "Rue des Essais",
        bureau,
    )


def test_the_building_form_reads_like_a_new_intervention(office):
    """« N° » sur la même ligne que « Rue », même au téléphone (constat R09-17)."""
    url = reverse("directory:building_update", args=[factories.building().pk])
    page = office.get(url).content.decode()
    assert '<label for="id_number">N°' in page
    assert "Numéro" not in page and page.count('class="field-row pair"') == 3


def test_building_corrected_to_a_known_address_is_refused(office):
    factories.building(street="Rue des Essais", number="4")
    typo = factories.building(street="Rue des Esais", number="4")
    response = office.post(
        reverse("directory:building_update", args=[typo.pk]),
        {"street": "rue des essais", "number": "4", "postal_code": "1000", "city": "Exempleville"},
    )
    assert response.status_code == 200
    assert "existe déjà" in response.content.decode()
    assert Building.objects.filter(street="Rue des Esais").exists()


def test_location_correction(office):
    logement = factories.location(floor="2", designation="21")
    response = office.post(
        reverse("directory:location_update", args=[logement.pk]),
        {"floor": "3", "designation": "31"},
    )
    assert response.status_code == 302
    logement.refresh_from_db()
    assert (logement.floor, logement.designation) == ("3", "31")


def test_the_person_sheet_is_in_cards_with_modify_on_its_page(office, bureau):
    """C-G7, point 12 de f4 dans « décidé contre fait » : la fiche d'une personne a le dessin de
    celle d'une régie : coordonnées et remarques en cartes, « Modifier » sur sa page, ses
    logements en rangées ; le formulaire n'est plus sur la fiche."""
    person = factories.person(
        phone="000 000 00 01", email="essai@exemple.test", notes="Clé chez le concierge"
    )
    logement = factories.location(floor="2", designation="21")
    services.record_occupant(
        location=logement, person=person, start_date=date(2026, 1, 1), actor=bureau
    )
    sheet = office.get(reverse("directory:person", args=[person.pk])).content.decode()
    update = reverse("directory:person_update", args=[person.pk])
    contact = sheet.split('<section class="info-card i-phone" aria-labelledby="person-contact">')
    assert (
        len(contact) == 2 and "000 000 00 01" in contact[1] and "essai@exemple.test" in contact[1]
    )
    assert '<section class="info-card i-file" aria-labelledby="person-notes">' in sheet
    assert f'<a class="button secondary i-edit" href="{update}">Modifier</a>' in sheet
    homes = sheet.split('<section class="dir-block" aria-labelledby="person-homes">')
    assert len(homes) == 2
    location = reverse("directory:location", args=[logement.pk])
    assert f'<a class="row-card" href="{location}">' in homes[1]
    assert 'name="phone"' not in sheet and 'name="notes"' not in sheet
    page = office.get(update).content.decode()
    for name in ("name", "phone", "email", "notes"):
        assert f'name="{name}"' in page, name
    data = {"name": person.name, "phone": "000 999 99 99", "email": "", "notes": ""}
    response = office.post(update, data)
    assert response.status_code == 302 and response["Location"] == reverse(
        "directory:person", args=[person.pk]
    )
    person.refresh_from_db()
    assert person.phone == "000 999 99 99"


@pytest.mark.parametrize(
    ("kind", "label"),
    [("logement", "N° ou nom du logement"), ("partie_commune", "Emplacement")],
)
def test_location_page_says_the_short_label_of_its_kind(office, kind, label):
    """Le libellé court de la nature du lieu, comme dans « Nouvelle intervention » (D-468)."""
    place = factories.location(kind=kind, designation="Buanderie")
    page = office.get(reverse("directory:location_update", args=[place.pk])).content.decode()
    assert f'<label for="id_designation">{label}</label>' in page
    assert "N° ou désignation du logement" not in page


def test_person_details_correction_is_journaled_without_values(office, bureau):
    person = factories.person(phone="000 000 00 00")
    # Adresse de la fiche : une page ouverte avant le déploiement y envoie encore son formulaire
    # (D-071) ; il est reçu comme sur « Modifier ».
    response = office.post(
        reverse("directory:person", args=[person.pk]),
        {"name": person.name, "phone": "000 999 99 99", "email": "", "notes": ""},
    )
    assert response.status_code == 302
    person.refresh_from_db()
    assert person.phone == "000 999 99 99"
    entry = AuditEntry.objects.get(action="person.update")
    assert (entry.field, entry.old_value, entry.new_value, entry.actor) == ("phone", "", "", bureau)


def test_person_details_can_be_erased(office):
    person = factories.person(email="essai@exemple.test", notes="Clé chez le concierge")
    response = office.post(reverse("directory:person_erase", args=[person.pk]))
    assert response.status_code == 302
    person.refresh_from_db()
    assert (person.phone, person.email, person.notes) == ("", "", "")
    assert Person.objects.filter(pk=person.pk).exists()


def test_requester_correction_journal_hides_contact_details(office):
    requester = factories.requester(phone="000 000 00 00")
    response = office.post(
        reverse("directory:requester_update", args=[requester.pk]),
        {
            "kind": "regie",
            "name": "Régie Fictive et Associés SA",
            "phone": "000 111 11 11",
            "email": "",
            "address": "",
            "notes": "",
        },
    )
    assert response.status_code == 302
    entries = {e.field: e for e in AuditEntry.objects.filter(action="requester.update")}
    assert entries["name"].new_value == "Régie Fictive et Associés SA"
    assert (entries["phone"].old_value, entries["phone"].new_value) == ("", "")


def test_directory_search(office):
    factories.requester(name="Régie Fictive SA")
    factories.building(street="Avenue des Essais", number="9")
    factories.person(name="Élodie Exemple")

    page = office.get(reverse("directory:index"), {"q": "fictive"}).content.decode()
    assert "Régie Fictive SA" in page
    page = office.get(reverse("directory:index"), {"q": "av essais 9"}).content.decode()
    assert "Avenue des Essais 9" in page
    page = office.get(reverse("directory:index"), {"q": "elodie"}).content.decode()
    assert "Élodie Exemple" in page


def test_new_occupant_chosen_from_a_request_contact(office, bureau):
    logement = factories.location()
    services.record_occupant(
        location=logement, person=factories.person(), start_date=date(2025, 1, 1), actor=bureau
    )
    contact = factories.person(name="Contact Devenu Occupant")
    url = reverse("directory:occupant", args=[logement.pk]) + f"?personne={contact.pk}"

    assert "Contact Devenu Occupant" in office.get(url).content.decode()
    response = office.post(url, {"person": contact.pk, "start_date": "2026-11-01"})

    assert response.status_code == 302
    assert logement.occupancies.get(end_date__isnull=True).person == contact
    assert Person.objects.filter(name="Contact Devenu Occupant").count() == 1


@pytest.mark.parametrize("odd", ["²", "1" * 30])
def test_odd_person_identifier_is_ignored_on_the_occupant_page(office, odd):
    logement = factories.location()
    url = reverse("directory:occupant", args=[logement.pk])
    assert office.get(url, {"personne": odd}).status_code == 200


def test_new_occupant_needs_a_name(office):
    logement = factories.location()
    response = office.post(
        reverse("directory:occupant", args=[logement.pk]), {"name": "", "start_date": "2026-11-01"}
    )
    assert response.status_code == 200
    assert "Indiquez le nom du nouvel occupant." in response.content.decode()
    assert not logement.occupancies.exists()


def test_location_corrected_to_an_existing_place_is_refused(office):
    building = factories.building()
    factories.location(building, floor="2", designation="21")
    other = factories.location(building, floor="2", designation="22")
    response = office.post(
        reverse("directory:location_update", args=[other.pk]), {"floor": "2e", "designation": "21"}
    )
    assert response.status_code == 200
    assert "Ce lieu existe déjà dans cet immeuble : " in response.content.decode()
    other.refresh_from_db()
    assert other.designation == "22"


def test_common_part_keeps_its_place(office):
    common_part = factories.location(kind="partie_commune", floor="", designation="Cave")
    response = office.post(
        reverse("directory:location_update", args=[common_part.pk]),
        {"floor": "-1", "designation": ""},
    )
    assert response.status_code == 200
    assert "Indiquez l&#x27;emplacement de la partie commune." in response.content.decode()


def test_unchanged_record_writes_no_journal(office):
    requester = factories.requester(phone="000 000 00 00")
    response = office.post(
        reverse("directory:requester_update", args=[requester.pk]),
        {
            "kind": requester.kind,
            "name": requester.name,
            "phone": requester.phone,
            "email": "",
            "address": "",
            "notes": "",
        },
        follow=True,
    )
    assert "Aucune modification." in response.content.decode()
    assert not AuditEntry.objects.filter(action="requester.update").exists()


def test_refused_correction_shows_the_saved_name(office):
    requester = factories.requester(name="Régie Enregistrée")
    response = office.post(
        reverse("directory:requester_update", args=[requester.pk]),
        {"kind": requester.kind, "name": "Nom Pas Enregistré", "email": "pas-une-adresse"},
    )
    page = response.content.decode()
    assert response.status_code == 200
    assert "Retour à la fiche Régie Enregistrée" in page  # la fiche garde l'enregistré
    assert 'value="Nom Pas Enregistré"' in page  # la saisie reste à corriger


def test_the_search_lists_only_the_groups_it_found(office):
    """Lot L5 (C-G18) : seuls les groupes trouvés, avec leur nombre ; les autres sur une ligne ;
    « Clients et régies » (décision 23) ; « Modifier », jamais « Corriger » (C-G19)."""
    agency = factories.requester("Régie Fictive des Pins", kind="regie")
    building = factories.building(street="Avenue des Pins", number="12", managing_agency=agency)
    page = office.get(reverse("directory:index"), {"q": "pins"}).content.decode()
    assert "<h2>Clients et régies (1)</h2>" in page and "<h2>Immeubles (1)</h2>" in page
    assert "<h2>Personnes" not in page and "<h2>Entreprises" not in page
    assert (
        '<p class="hint dir-empty">Rien trouvé parmi : personnes, entreprises sous-traitantes.</p>'
        in page
    )
    main = page.split("</form>")[1]
    assert "Aucun" not in main and "Demandeurs" not in main
    nothing = office.get(reverse("directory:index"), {"q": "zzz"}).content.decode()
    assert "Aucun résultat pour « zzz »" in nothing and "<h2>" not in nothing.split("</form>")[1]
    short = office.get(reverse("directory:index"), {"q": "z"}).content.decode()
    assert "Tapez au moins deux lettres." in short
    sheet = office.get(reverse("directory:building", args=[building.pk])).content.decode()
    assert "Modifier l'immeuble" in sheet and "Corriger" not in sheet
