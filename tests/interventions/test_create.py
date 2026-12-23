"""Saisie d'une demande sur un seul écran (US2-1 à US2-4, FR-021 à FR-024, D-023 à D-025)."""

import re
from datetime import date

import pytest

from apps.core.models import AuditEntry
from apps.directory import services as directory_services
from apps.directory.models import Building, Location, Occupancy, Person, Requester
from apps.interventions.models import Intervention
from tests import factories

pytestmark = pytest.mark.django_db

URL = "/interventions/nouvelle/"

# Demande téléphonique complète, tout inconnu du répertoire. Données inventées.
PHONE_CALL = {
    "requester_id": "",
    "requester_name": "Régie Fictive du Lac SA",
    "requester_kind": "regie",
    "requester_phone": "000 000 00 00",
    "requester_email": "",
    "building_id": "",
    "street": "Avenue des Essais",
    "number": "12",
    "postal_code": "1000",
    "city": "Exempleville",
    "location_id": "",
    "location_kind": "logement",
    "floor": "2e",
    "designation": "App. 21",
    "contact_id": "",
    "contact_name": "Camille Exemple",
    "contact_phone": "000 111 11 11",
    "contact_role": "occupant",
    "description": "Fuite sous l'évier de la cuisine.",
    "priority": "normal",
    "work_order_ref": "",
    "invoice_id": "",
    "invoice_name": "",
    "invoice_kind": "",
    "invoice_phone": "",
    "invoice_email": "",
}


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _post(client, **changes):
    return client.post(URL, {**PHONE_CALL, **changes})


def _created(response) -> Intervention:
    assert response.status_code == 302, response.content.decode()[:2000]
    number = re.fullmatch(r"/interventions/(\d{4}-\d{4,})/", response.url).group(1)
    return Intervention.objects.get(number=number)


def test_the_form_is_a_single_screen(office):
    page = office.get(URL).content.decode()
    for legend in ("Demandeur", "Lieu", "Demande"):
        assert f"<legend>{legend}</legend>" in page
    # La facture, repliée sous son titre (D-468) : par défaut, elle va au demandeur.
    assert "<summary>Facturer à quelqu'un d'autre</summary>" in page
    # Partie facultative : « (facultatif) » invariable après sa légende (D-364).
    assert '<legend>Contact sur place <span class="optional">(facultatif)</span></legend>' in page
    # La demande seule dans le contenu ; la recherche et la déconnexion sont dans l'enveloppe.
    main = page[page.index('<main id="contenu"') : page.index("</main>")]
    assert main.count("<form") == 1


def test_phone_call_with_everything_unknown(office, bureau):
    intervention = _created(_post(office))

    year = date.today().year
    assert re.fullmatch(rf"{year}-\d{{4}}", intervention.number)
    assert (intervention.status, intervention.priority) == ("a_planifier", "normal")
    assert intervention.created_by == bureau
    assert intervention.requester.name == "Régie Fictive du Lac SA"
    assert intervention.requester.kind == "regie"
    assert intervention.invoice_recipient is None  # la facture va au demandeur
    assert str(intervention.location.building) == "Avenue des Essais 12, 1000 Exempleville"
    assert (intervention.location.kind, intervention.location.floor) == ("logement", "2e")
    assert intervention.onsite_contact.name == "Camille Exemple"
    assert intervention.onsite_contact_role == "occupant"
    # Logement sans occupant : le contact « occupant » en devient l'occupant (D-024).
    occupancy = Occupancy.objects.get(location=intervention.location)
    assert (occupancy.person, occupancy.end_date) == (intervention.onsite_contact, None)
    # Nouvel immeuble demandé par une régie : géré par elle (D-025).
    assert intervention.location.building.managing_agency == intervention.requester


def test_the_detail_page_confirms_the_number(office):
    response = _post(office)
    follow = office.get(response.url)
    intervention = _created(response)
    assert intervention.number in follow.content.decode()
    assert f"Intervention {intervention.number} enregistrée." in follow.content.decode()


def test_journal_of_a_new_request(office, bureau):
    intervention = _created(_post(office))
    actions = set(AuditEntry.objects.filter(actor=bureau).values_list("action", "object_type"))
    assert {
        ("intervention.create", "intervention"),
        ("requester.create", "requester"),
        ("building.create", "building"),
        ("location.create", "location"),
        ("person.create", "person"),
        ("occupancy.start", "occupancy"),
    } <= actions
    create = AuditEntry.objects.get(action="intervention.create")
    assert (create.object_id, create.new_value) == (str(intervention.pk), intervention.number)


def test_same_place_written_differently_is_not_duplicated(office):
    first = _created(_post(office))
    second = _created(
        _post(
            office,
            requester_name="régie fictive du lac sa",
            street="av. des essais",
            city="EXEMPLEVILLE",
            floor="2ème étage",
            designation="21",
            contact_name="camille exemple",
        )
    )
    assert second.location == first.location
    assert second.requester == first.requester
    assert second.onsite_contact == first.onsite_contact
    assert (Building.objects.count(), Location.objects.count(), Requester.objects.count()) == (
        1,
        1,
        1,
    )
    assert Person.objects.count() == 1


def test_known_entries_chosen_from_the_suggestions(office):
    requester = factories.requester(name="Gérance Fictive")
    logement = factories.location(floor="1", designation="11")
    intervention = _created(
        _post(
            office,
            requester_id=requester.pk,
            requester_name="",
            requester_kind="",
            building_id=logement.building.pk,
            street="",
            number="",
            postal_code="",
            city="",
            location_id=logement.pk,
            floor="",
            designation="",
        )
    )
    assert (intervention.requester, intervention.location) == (requester, logement)


def test_namesakes_must_be_chosen_from_the_list(office):
    factories.requester(name="Jean Exemple", kind="particulier")
    factories.requester(name="Jean Exemple", kind="particulier")
    response = _post(office, requester_name="Jean Exemple", requester_kind="particulier")
    assert response.status_code == 200
    assert "Plusieurs demandeurs" in response.content.decode()
    assert not Intervention.objects.exists()


def test_another_invoice_recipient(office):
    owner = factories.requester(name="Propriétaire Fictif", kind="proprietaire")
    by_choice = _created(_post(office, invoice_id=owner.pk))
    assert by_choice.invoice_recipient == owner

    new_one = _created(
        _post(office, invoice_name="Administration Fictive", invoice_kind="administration")
    )
    assert new_one.invoice_recipient.kind == "administration"
    assert new_one.invoice_recipient != new_one.requester


@pytest.mark.parametrize("place", ["Buanderie", "Local à vélos"])
def test_common_part_with_proposed_or_free_place(office, place):
    intervention = _created(
        _post(
            office,
            location_kind="partie_commune",
            floor="",
            designation=place,
            contact_name="Concierge Fictif",
            contact_role="concierge",
        )
    )
    assert intervention.location.kind == "partie_commune"
    assert intervention.location.designation == place
    assert not Occupancy.objects.exists()


def test_proposed_common_places(office):
    page = office.get(URL).content.decode()
    for place in ("Buanderie", "Cave", "Cage d&#x27;escalier"):
        assert f'<option value="{place}">' in page


def test_existing_occupant_is_never_replaced_by_a_call(office, bureau):
    logement = factories.location(floor="2", designation="21")
    occupant = factories.person(name="Occupant Actuel")
    directory_services.record_occupant(
        location=logement, person=occupant, start_date=date(2025, 1, 1), actor=bureau
    )
    response = _post(
        office,
        building_id=logement.building.pk,
        location_id=logement.pk,
        contact_name="Autre Personne",
        contact_role="occupant",
    )
    _created(response)
    assert logement.occupancies.get().person == occupant
    follow = office.get(response.url).content.decode()
    assert "Autre Personne y habite maintenant" in follow  # la question est au bureau (D-782)


def test_existing_building_is_not_changed_by_a_request(office):
    building = factories.building(street="Rue des Essais", number="7")
    _created(_post(office, building_id=building.pk, street="", number="", postal_code="", city=""))
    building.refresh_from_db()
    assert building.managing_agency is None


def test_new_building_requested_by_a_private_person_has_no_agency(office):
    intervention = _created(
        _post(office, requester_name="Particulier Fictif", requester_kind="particulier")
    )
    assert intervention.location.building.managing_agency is None


def test_urgent_priority(office):
    assert _created(_post(office, priority="urgent")).priority == "urgent"


def test_missing_information_is_explained_in_french(office):
    response = office.post(URL, {"location_kind": "logement", "priority": "normal"})
    page = response.content.decode()
    assert response.status_code == 200
    for message in (
        "Indiquez le demandeur.",
        "Indiquez la rue.",
        "Indiquez le NPA.",
        "Indiquez la localité.",
        "Décrivez la demande.",
    ):
        assert message in page, message
    assert "Indiquez l&#x27;étage" not in page  # facultatif (D-737)
    assert not Intervention.objects.exists()


def test_new_requester_needs_a_kind(office):
    response = _post(office, requester_kind="")
    assert "Choisissez le type de demandeur." in response.content.decode()


def test_postal_code_format(office):
    response = _post(office, postal_code="10A0")
    assert "Le NPA compte 4 chiffres (5 en France)." in response.content.decode()


def test_common_part_needs_a_place(office):
    response = _post(office, location_kind="partie_commune", floor="", designation="")
    assert "Indiquez l&#x27;emplacement" in response.content.decode()


def test_chosen_location_must_belong_to_the_building(office):
    building = factories.building()
    elsewhere = factories.location()
    response = _post(office, building_id=building.pk, location_id=elsewhere.pk)
    assert response.status_code == 200
    assert "Ce lieu n&#x27;appartient pas à l&#x27;immeuble choisi." in response.content.decode()
    assert not Intervention.objects.exists()


def test_concierge_of_the_building_is_reused_for_its_other_places(office):
    building = factories.building()
    laundry = factories.location(building, kind="partie_commune", floor="", designation="Buanderie")
    first = _created(
        _post(
            office,
            building_id=building.pk,
            location_id=laundry.pk,
            contact_name="Concierge Fictif",
            contact_role="concierge",
        )
    )
    second = _created(
        _post(
            office,
            building_id=building.pk,
            location_kind="partie_commune",
            floor="",
            designation="Cave",
            contact_name="concierge fictif",
            contact_role="concierge",
        )
    )
    elsewhere = _created(_post(office, contact_name="Concierge Fictif", contact_role="concierge"))
    assert second.onsite_contact == first.onsite_contact
    # Même nom et même numéro : la même personne, dans un autre immeuble aussi (D-782).
    assert elsewhere.onsite_contact == first.onsite_contact
    namesake = _created(
        _post(
            office,
            contact_name="Concierge Fictif",
            contact_phone="022 000 00 98",
            contact_role="concierge",
        )
    )
    assert namesake.onsite_contact != first.onsite_contact


def test_longest_entries_are_recognised_the_second_time(office):
    """« œ » s'écrit « oe » dans les clés : elles restent sous leur longueur maximale."""
    longest = {
        "requester_name": "œ" * 200,
        "street": "œ" * 200,
        "number": "œ" * 20,
        "city": "œ" * 100,
        "floor": "œ" * 50,
        "designation": "œ" * 100,
        "contact_name": "œ" * 200,
    }
    first = _created(_post(office, **longest))
    second = _created(_post(office, **longest))
    assert second.requester == first.requester
    assert second.location == first.location
    assert second.onsite_contact == first.onsite_contact


@pytest.mark.parametrize("odd", ["²", "1" * 30, "9" * 5000])
def test_odd_identifiers_are_refused_without_server_error(office, odd):
    response = _post(office, building_id=odd, location_id=odd, contact_id=odd, requester_id=odd)
    assert response.status_code == 200
    assert not Intervention.objects.exists()


def test_the_sheet_it_comes_from_chooses_the_agency_or_the_address(office):
    """Depuis la fiche d'une régie, d'un immeuble ou d'un logement (C-G7, D-597)."""
    regie = factories.requester()
    building = factories.building()
    dwelling = factories.location(building)
    url = URL

    page = office.get(f"{url}?demandeur={regie.pk}").content.decode()
    assert f'name="requester_id" value="{regie.pk}"' in page
    assert 'name="building_id" value=""' in page

    page = office.get(f"{url}?immeuble={building.pk}").content.decode()
    assert f'name="building_id" value="{building.pk}"' in page
    assert re.search(r'name="requester_id" value=""', page)

    # Le logement amène son immeuble.
    page = office.get(f"{url}?logement={dwelling.pk}").content.decode()
    assert f'name="building_id" value="{building.pk}"' in page
    assert f'name="location_id" value="{dwelling.pk}"' in page


@pytest.mark.parametrize(
    "query", ["demandeur=999999", "immeuble=abc", "immeuble=1e3", "logement=-1", "logement=999999"]
)
def test_a_sheet_that_is_not_found_chooses_nothing(office, query):
    """Seul un objet trouvé est repris (TM-097) ; rien n'est écrit."""
    response = office.get(f"{URL}?{query}")
    assert response.status_code == 200
    page = response.content.decode()
    assert re.search(r'name="requester_id" value=""', page)
    assert 'name="building_id" value=""' in page
    assert not Intervention.objects.exists()
