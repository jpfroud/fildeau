"""« Contact sur place : C'est le demandeur » (constats R05-5 et R05-6, D-735).

Le nom et le téléphone ne s'écrivent qu'une fois, et l'ouvrier sait chez qui il va ; sans contact,
la fiche du bureau le dit. Le terrain lit le contact sur place, jamais le demandeur ni la
facturation. Noms, adresses et numéros inventés.
"""

import html
import re
from datetime import date

import pytest
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.directory import history
from apps.directory.models import Occupancy, Person
from apps.interventions.models import Intervention
from tests import factories
from tests.interventions.test_create import PHONE_CALL, URL, _created

pytestmark = pytest.mark.django_db

NAME, PHONE = "Mme Lise Modèle", "079 000 60 01"
# Un particulier appelle pour chez lui : rien n'est écrit dans « Contact sur place ».
OWN_HOME = PHONE_CALL | {
    "requester_name": NAME,
    "requester_kind": "particulier",
    "requester_phone": PHONE,
    "contact_name": "",
    "contact_phone": "",
}
TICKED = {"contact_is_requester": "1"}
WARNING = "Le technicien ne verra ni nom ni téléphone."


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _page(client, url) -> str:
    response = client.get(url)
    assert response.status_code == 200
    return html.unescape(response.content.decode())


def _box(page: str) -> tuple[bool, str]:
    """La case de « Contact sur place » : cochée ou non, et son texte."""
    box = r'<input type="checkbox"[^>]*name="contact_is_requester".*?</label>'
    line = re.search(box, page, re.S)
    text = " ".join(re.sub(r"<[^>]+>", "", line[0]).split())
    return " checked" in line[0], text


def _detail(intervention) -> str:
    return reverse("interventions:detail", kwargs={"number": intervention.number})


def _update(intervention) -> str:
    return reverse("interventions:update", kwargs={"number": intervention.number})


# Enregistrer -------------------------------------------------------------------------------------


def test_the_requester_is_the_contact_without_being_written_twice(office):
    created = _created(office.post(URL, OWN_HOME | TICKED))
    contact = created.onsite_contact
    assert (contact.name, contact.phone) == (NAME, PHONE)
    assert created.onsite_contact_role == "occupant"
    # Chez elle : le logement n'avait pas d'occupant (D-024).
    assert Occupancy.objects.get(location=created.location).person == contact


def test_a_requester_chosen_in_the_directory_is_the_contact_too(office):
    owner = factories.requester(name=NAME, kind="particulier", phone=PHONE)
    created = _created(office.post(URL, OWN_HOME | TICKED | {"requester_id": owner.pk}))
    assert (created.onsite_contact.name, created.onsite_contact.phone) == (NAME, PHONE)


def test_what_the_box_hides_does_not_count(office):
    """Un autre contact écrit ou choisi avant de cocher la case : il n'est plus à l'écran, il n'est
    pas enregistré, et une erreur sur lui ne bloque rien."""
    other = factories.person(name="Autre Personne")
    hidden = {"contact_id": other.pk, "contact_name": "Camille Exemple", "contact_phone": "0" * 60}
    created = _created(office.post(URL, OWN_HOME | TICKED | hidden))
    assert created.onsite_contact.name == NAME
    assert not Person.objects.filter(name="Camille Exemple").exists()


def test_without_the_box_nothing_is_added(office):
    """Case décochée, ou page ouverte avant cette version : aucun contact inventé."""
    assert _created(office.post(URL, OWN_HOME)).onsite_contact is None


def test_the_same_person_from_one_visit_to_the_next(office):
    first = _created(office.post(URL, OWN_HOME | TICKED))
    second = _created(office.post(URL, OWN_HOME | TICKED | {"requester_name": "mme lise MODÈLE"}))
    assert second.onsite_contact == first.onsite_contact
    assert Person.objects.count() == 1


def test_the_worker_gets_the_number_written_in_the_box(office):
    """Le numéro donné aujourd'hui, même si le répertoire en gardait un autre : c'est celui que la
    case montre. L'ancien passe dans les notes de la personne ; le journal ne dit que l'élément."""
    factories.requester(name=NAME, kind="particulier", phone="079 000 60 99")
    known = _created(office.post(URL, OWN_HOME | TICKED | {"requester_phone": ""})).onsite_contact
    assert known.phone == "079 000 60 99"
    again = _created(office.post(URL, OWN_HOME | TICKED)).onsite_contact
    assert (again.pk, again.phone) == (known.pk, PHONE)
    assert again.notes == "Ancien numéro : 079 000 60 99"
    entries = AuditEntry.objects.filter(action="person.update", object_id=str(known.pk))
    assert {entry.field: entry.new_value for entry in entries} == {"phone": "", "notes": ""}


def test_another_way_to_write_the_same_number_changes_nothing(office):
    first = _created(office.post(URL, OWN_HOME | TICKED)).onsite_contact
    typed = {"requester_phone": "+41 79 000 60 01"}
    again = _created(office.post(URL, OWN_HOME | TICKED | typed)).onsite_contact
    assert (again.pk, again.phone, again.notes) == (first.pk, PHONE, "")


def test_a_namesake_elsewhere_in_the_building_is_not_changed(office):
    """Même nom, autre logement, autre numéro : peut-être quelqu'un d'autre. Sa fiche ne change pas,
    et l'ouvrier a le numéro de celle qui appelle."""
    upstairs = {"floor": "4e", "designation": "App. 41", "requester_phone": "079 000 60 77"}
    other = _created(office.post(URL, OWN_HOME | TICKED | upstairs)).onsite_contact
    caller = _created(office.post(URL, OWN_HOME | TICKED)).onsite_contact
    other.refresh_from_db()
    assert (other.phone, other.notes) == ("079 000 60 77", "")
    assert caller != other and caller.phone == PHONE


def test_a_requester_without_a_number_keeps_the_one_already_known(office):
    first = _created(office.post(URL, OWN_HOME | TICKED)).onsite_contact
    factories.requester(name="Mme Sans Numéro", kind="particulier")
    nobody = {"requester_name": "Mme Sans Numéro", "requester_phone": ""}
    assert _created(office.post(URL, OWN_HOME | TICKED | nobody)).onsite_contact.phone == ""
    first.refresh_from_db()
    assert first.phone == PHONE


def test_a_company_on_the_spot_is_the_contact_when_the_office_says_so(office):
    created = _created(
        office.post(URL, PHONE_CALL | TICKED | {"contact_name": "", "contact_role": "autre"})
    )
    assert created.onsite_contact.name == PHONE_CALL["requester_name"]
    assert created.onsite_contact_role == "autre"
    assert not Occupancy.objects.exists()


def test_the_box_without_a_requester_only_asks_for_the_requester(office):
    page = html.unescape(
        office.post(URL, OWN_HOME | TICKED | {"requester_name": ""}).content.decode()
    )
    assert "Indiquez le demandeur." in page
    assert _box(page) == (True, f"C'est le demandeur ({PHONE})")
    assert not Intervention.objects.exists()


# La case, à l'ouverture de la page ---------------------------------------------------------------


def test_a_blank_page_names_nobody(office):
    assert _box(_page(office, URL)) == (False, "C'est le demandeur")


@pytest.mark.parametrize(
    ("kind", "ticked"),
    [("particulier", True), ("regie", False), ("proprietaire", False), ("administration", False)],
)
def test_ticked_beforehand_for_a_private_person_only(office, kind, ticked):
    owner = factories.requester(name=NAME, kind=kind, phone=PHONE)
    page = _page(office, history.new_link(requester=owner))
    assert _box(page) == (ticked, f"C'est le demandeur ({NAME}, {PHONE})")
    # Ce que lit le script quand un autre demandeur est choisi.
    hidden = re.search(r'<input type="hidden" name="requester_id"[^>]*>', page)[0]
    assert f'data-name="{NAME}"' in hidden and f'data-phone="{PHONE}"' in hidden
    assert f'data-kind="{kind}"' in hidden


def test_a_page_that_comes_back_keeps_the_box_and_escapes_the_name(office):
    typed = OWN_HOME | {"requester_name": "<b>Mme</b> Modèle", "description": ""}
    raw = office.post(URL, typed | TICKED).content.decode()
    assert "C'est le demandeur" in html.unescape(raw) and "<b>Mme</b>" not in raw
    assert _box(html.unescape(raw).replace("<b>", "").replace("</b>", ""))[0]
    # Décochée à la main, elle ne se recoche pas toute seule.
    assert not _box(html.unescape(office.post(URL, typed).content.decode()))[0]


# Correction d'une intervention -------------------------------------------------------------------


def _unchanged(intervention, page: str, **changes) -> dict:
    """Ce que la page de correction renvoie quand on n'y touche pas."""
    sent = {
        "requester_id": intervention.requester_id,
        "building_id": intervention.location.building_id,
        "location_id": intervention.location_id,
        "contact_id": intervention.onsite_contact_id or "",
        "contact_role": "occupant",
        "description": intervention.description,
        "priority": intervention.priority,
        "version": intervention.version,
    }
    return sent | (TICKED if _box(page)[0] else {}) | changes


def test_correcting_something_else_never_adds_a_contact(office, bureau):
    owner = factories.requester(name=NAME, kind="particulier", phone=PHONE)
    job = factories.intervention(bureau, requester_=owner)
    page = _page(office, _update(job))
    assert _box(page) == (False, f"C'est le demandeur ({NAME}, {PHONE})")
    office.post(_update(job), _unchanged(job, page, description="Autre description."))
    job.refresh_from_db()
    assert (job.description, job.onsite_contact) == ("Autre description.", None)


def test_the_box_of_a_correction_says_when_the_contact_is_the_requester(office, bureau):
    owner = factories.requester(name=NAME, kind="particulier", phone=PHONE)
    factories.person(name=NAME, phone=PHONE)  # une homonyme, ailleurs
    contact = factories.person(name=NAME, phone=PHONE)
    job = factories.intervention(
        bureau, requester_=owner, onsite_contact=contact, onsite_contact_role="occupant"
    )
    page = _page(office, _update(job))
    assert _box(page)[0]
    answer = office.post(_update(job), _unchanged(job, page), follow=True)
    assert "Aucune modification." in answer.content.decode()
    job.refresh_from_db()
    assert (job.onsite_contact, job.version) == (contact, 1)


def test_the_box_of_a_correction_stays_empty_for_another_contact(office, bureau):
    job = factories.intervention(
        bureau,
        requester_=factories.requester(name=NAME, kind="particulier", phone=PHONE),
        onsite_contact=factories.person(name="Camille Exemple"),
        onsite_contact_role="occupant",
    )
    assert not _box(_page(office, _update(job)))[0]


def test_adding_the_requester_as_contact_from_the_correction(office, bureau):
    owner = factories.requester(name=NAME, kind="particulier", phone=PHONE)
    job = factories.intervention(bureau, requester_=owner)
    office.post(_update(job), _unchanged(job, _page(office, _update(job))) | TICKED)
    job.refresh_from_db()
    assert (job.onsite_contact.name, job.onsite_contact.phone) == (NAME, PHONE)


# Un bon reçu -------------------------------------------------------------------------------------


# Un e-mail sans pièce jointe, dont le texte tient lieu de bon (D-449).
LETTER = {"problem": "no_attachment", "message_text": "Bonjour, une fuite chez moi."}


def _from_order(order) -> str:
    return reverse("intake:create_request", kwargs={"pk": order.pk})


def test_a_received_order_of_a_private_person_has_the_box_ticked(office):
    owner = factories.requester(name=NAME, kind="particulier", phone=PHONE)
    order = factories.received_order(proposed_requester=owner, **LETTER)
    assert _box(_page(office, _from_order(order))) == (
        True,
        f"C'est le demandeur ({NAME}, {PHONE})",
    )
    sent = OWN_HOME | TICKED | {"requester_id": owner.pk}
    created = _created(office.post(_from_order(order), sent))
    assert created.onsite_contact.name == NAME


def test_a_received_order_that_names_a_contact_keeps_him(office):
    read = LETTER | {"proposed_contact_name": "Camille Exemple"}
    for kind in ("regie", "particulier"):
        owner = factories.requester(name=NAME, kind=kind)
        order = factories.received_order(proposed_requester=owner, **read)
        page = _page(office, _from_order(order))
        assert not _box(page)[0], kind
        assert 'name="contact_name" value="Camille Exemple"' in page


# Sans contact : la fiche du bureau le dit, sans rien bloquer --------------------------------------


def _warned(client, url) -> bool:
    page = _page(client, url)
    found = WARNING in page
    assert found == ("Ajouter un contact" in page)
    return found


def test_saving_without_a_contact_says_what_the_worker_will_not_see(office):
    created = _created(office.post(URL, PHONE_CALL | {"contact_name": "", "contact_phone": ""}))
    page = _page(office, _detail(created))
    assert page.count(WARNING) == 1
    link = re.search(rf'<a[^>]*href="{_update(created)}#contact-sur-place"[^>]*>(.*?)</a>', page)
    assert link and "Ajouter un contact" in link[1]
    assert 'id="contact-sur-place"' in _page(office, _update(created))


def test_the_warning_stops_with_a_contact_a_concierge_or_the_end_of_the_work(office, bureau):
    job = factories.intervention(bureau)
    assert _warned(office, _detail(job))
    day = date(2026, 12, 1)
    planned = {"appointment_start_date": day, "appointment_end_date": day}
    planned |= {"appointment_slot": "journee"}
    for status in ("planifiee", "en_cours", "a_poursuivre"):
        factories.force_status(job, status, **planned)
        assert _warned(office, _detail(job)), status
    for status in ("terminee", "facturee", "non_facturable", "annulee"):
        factories.force_status(job, status, **planned)
        assert not _warned(office, _detail(job)), status
    named = factories.intervention(
        bureau, onsite_contact=factories.person(), onsite_contact_role="occupant"
    )
    assert not _warned(office, _detail(named))
    # Le technicien voit aussi le concierge de l'immeuble (FR-026).
    looked_after = factories.building(concierge=factories.person(name="Paul Modèle"))
    guarded = factories.intervention(bureau, location_=factories.location(looked_after))
    assert not _warned(office, _detail(guarded))


def test_the_warning_is_not_for_a_maintenance_visit(office, bureau):
    job = factories.intervention(bureau, kind="entretien", due_date=date(2026, 12, 1))
    assert not _warned(office, _detail(job))


def test_work_already_done_says_it_once_when_saved(office, technicien):
    """« Travail déjà fait » : dit à l'enregistrement, plus ensuite."""
    today = date.today().isoformat()
    done = {
        "contact_name": "",
        "contact_phone": "",
        "start_date": today,
        "end_date": today,
        "slot": "journee",
        "workers": [technicien.pk],
        "already_done": "on",
        "token": re.search(r'name="token" value="([^"]+)"', _page(office, URL))[1],
    }
    answer = office.post(URL, PHONE_CALL | done)
    assert answer.status_code == 302 and answer.url.endswith("?fait=1")
    assert _warned(office, answer.url)
    assert not _warned(office, answer.url.removesuffix("?fait=1"))


# Droits : le terrain lit le contact sur place, et lui seul ----------------------------------------


def _planned(office, technicien, **changes) -> Intervention:
    today = date.today().isoformat()
    token = re.search(r'name="token" value="([^"]+)"', _page(office, URL))[1]
    meeting = {
        "start_date": today,
        "end_date": today,
        "slot": "journee",
        "workers": [technicien.pk],
        "token": token,
    }
    return _created(office.post(URL, OWN_HOME | meeting | changes))


def test_the_worker_reads_who_he_visits_and_can_call(login_client, office, technicien):
    job = _planned(office, technicien, **TICKED)
    page = _page(login_client(technicien), _field(job))
    assert NAME in page and PHONE in page and 'href="tel:' in page
    assert "Demandeur" not in page and "Facture" not in page


def test_the_worker_never_reads_an_agency_nor_who_pays(login_client, office, technicien):
    """Case décochée pour une régie : ni son nom, ni son téléphone, ni la personne à facturer."""
    hidden = {
        "requester_name": "Régie Cachée SA",
        "requester_kind": "regie",
        "requester_phone": "022 000 60 02",
        "requester_email": "regie-cachee@exemple.test",
        "invoice_name": "Payeur Caché SA",
        "invoice_kind": "proprietaire",
        "invoice_phone": "022 000 60 03",
    }
    job = _planned(office, technicien, **hidden)
    client = login_client(technicien)
    secret = ("Régie Cachée", "000 60 02", "0006002", "regie-cachee")
    secret = (*secret, "Payeur", "000 60 03", "0006003")
    for url in (_field(job), reverse("field:planning")):
        page = _page(client, url)
        assert job.location.building.street in page
        assert [value for value in secret if value in page] == [], url
    assert "aucun" in _page(client, _field(job))
    assert client.get(_update(job)).status_code == 403


def _field(intervention) -> str:
    return reverse("field:detail", kwargs={"number": intervention.number})
