"""Plusieurs contacts sur place (demande du client du 30.12.2026, D-872) : cinq au plus, chacun avec
son nom, son téléphone et son rôle. Le premier reste dans l'intervention, les suivants dans leur
table ; aucun n'est oublié par la recherche, le répertoire ou le technicien. Noms inventés.
"""

import html
from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.directory import services as directory
from apps.directory.models import Occupancy, Person
from apps.directory.pickers import MAX_CONTACTS, MORE_CONTACTS
from apps.directory.removal import Removal
from apps.interventions import occupants, services, tracking
from apps.interventions.forms import SAME_CONTACT
from apps.interventions.models import Intervention, OnsiteContact
from tests import factories
from tests.interventions.test_create import PHONE_CALL, URL, _created

pytestmark = pytest.mark.django_db

THREE = PHONE_CALL | {
    "contact2_name": "Paul Modèle",
    "contact2_phone": "079 000 72 02",
    "contact2_role": "concierge",
    "contact3_name": "Lise Voisine",
    "contact3_phone": "079 000 72 03",
    "contact3_role": "autre",
}


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _url(job, name="detail", space="interventions") -> str:
    return reverse(f"{space}:{name}", args=[job.number])


def _page(client, url) -> str:
    response = client.get(url)
    assert response.status_code == 200
    return html.unescape(response.content.decode())


def _contacts(job) -> list[tuple[str, str]]:
    job = Intervention.objects.get(pk=job.pk)
    return [(one.person.name, one.role) for one in job.contacts]


def _with(actor, *people, **extra) -> Intervention:
    """Une intervention avec ces contacts : (nom, rôle), le premier d'abord."""
    first, *others = [(factories.person(name), role) for name, role in people]
    job = factories.intervention(
        actor, onsite_contact=first[0], onsite_contact_role=first[1], **extra
    )
    for position, (person, role) in enumerate(others, start=2):
        OnsiteContact.objects.create(intervention=job, person=person, role=role, position=position)
    return job


def _sent(client, job, **changes) -> dict:
    """Ce que la page « Modifier » enverrait, avec ces changements."""
    initial = client.get(_url(job, "update")).context["form"].initial
    return {name: "" if value is None else value for name, value in initial.items()} | changes


def _journal(job) -> list[tuple[str, str]]:
    entries = AuditEntry.objects.filter(
        action="intervention.update", object_id=str(job.pk), field="more_contacts"
    )
    return list(entries.order_by("pk").values_list("old_value", "new_value"))


# Enregistrer -------------------------------------------------------------------------------------


def test_three_contacts_are_kept_in_their_order_and_shown_to_the_office(office):
    job = _created(office.post(URL, THREE))
    assert _contacts(job) == [
        ("Camille Exemple", "occupant"),
        ("Paul Modèle", "concierge"),
        ("Lise Voisine", "autre"),
    ]
    assert job.onsite_contact.name == "Camille Exemple"
    page = _page(office, _url(job))
    assert "Contacts sur place" in page
    for phone in ("000 111 11 11", "079 000 72 02", "079 000 72 03"):
        assert phone in page
    # Le concierge écrit parmi les contacts devient celui de l'immeuble (FR-025), dit une fois.
    assert job.location.building.concierge.name == "Paul Modèle"
    assert "<dt>Concierge</dt>" not in page


def test_five_contacts_at_most(office):
    names = ["Anne Un", "Bernard Deux", "Claire Trois", "Denis Quatre"]
    more = {f"{key}_name": name for key, name in zip(MORE_CONTACTS, names, strict=True)}
    job = _created(office.post(URL, PHONE_CALL | more | {"contact6_name": "Six Refusé"}))
    assert len(_contacts(job)) == MAX_CONTACTS == 5
    assert not Person.objects.filter(name="Six Refusé").exists()


def test_a_contact_more_does_not_live_there_by_default(office):
    """Seul un « Occupant » habite là ; le rôle d'un contact de plus est « Autre » d'avance."""
    data = PHONE_CALL | {"contact_role": "autre", "contact2_name": "Paul Modèle"}
    job = _created(office.post(URL, data))
    assert _contacts(job)[1] == ("Paul Modèle", "autre")
    assert not Occupancy.objects.exists()
    data = data | {"designation": "App. 22", "contact3_name": "Eva Logée"}
    job = _created(office.post(URL, data | {"contact3_role": "occupant"}))
    assert Occupancy.objects.get(location=job.location).person.name == "Eva Logée"


def test_without_a_first_contact_the_next_one_takes_its_place(office):
    data = THREE | {"contact_name": "", "contact_phone": ""}
    job = _created(office.post(URL, data))
    assert job.onsite_contact.name == "Paul Modèle"
    assert job.onsite_contact_role == "concierge"
    assert _contacts(job)[1:] == [("Lise Voisine", "autre")]


def test_a_contact_known_in_the_building_is_not_written_twice(office):
    first = _created(office.post(URL, THREE))
    again = _created(office.post(URL, THREE | {"designation": "App. 30"}))
    assert _contacts(again) == _contacts(first)
    assert Person.objects.filter(name="Lise Voisine").count() == 1


# Refuser -----------------------------------------------------------------------------------------


def _refused(client, data) -> str:
    response = client.post(URL, data)
    assert response.status_code == 200
    assert not Intervention.objects.exists()
    return html.unescape(response.content.decode())


def test_the_same_person_twice_is_refused(office):
    known = factories.person("Paul Modèle")
    twice = {"contact2_name": "", "contact2_id": known.pk, "contact3_id": known.pk}
    assert SAME_CONTACT in _refused(office, THREE | twice)
    assert SAME_CONTACT in _refused(office, THREE | {"contact3_name": "paul  MODELE"})
    owner = {"contact_is_requester": "1", "contact2_name": PHONE_CALL["requester_name"]}
    assert SAME_CONTACT in _refused(office, THREE | owner)


def test_two_records_of_the_same_name_are_two_people(office):
    one, two = factories.person("Paul Modèle"), factories.person("Paul Modèle")
    data = PHONE_CALL | {"contact2_id": one.pk, "contact3_id": two.pk}
    assert len(_contacts(_created(office.post(URL, data)))) == 3


def test_two_records_of_the_same_name_can_be_saved_again(office, bureau):
    """« C'est le demandeur » est cochée d'avance : la fiche choisie compte, pas son seul nom."""
    job = _with(bureau, ("Jean Dupré", "autre"), ("Jean Dupré", "autre"))
    job.requester.name, job.requester.phone = "Jean Dupré", ""
    job.requester.save()
    before = [one.person.pk for one in job.contacts]
    data = _sent(office, job, description="Autre texte.")
    assert data["contact_is_requester"]
    assert office.post(_url(job, "update"), data).status_code == 302
    job = Intervention.objects.get(pk=job.pk)
    assert job.description == "Autre texte." and [c.person.pk for c in job.contacts] == before


def test_what_is_written_comes_back_open_with_its_error(office):
    data = PHONE_CALL | {"contact2_phone": "079 000 72 02", "description": ""}
    page = _refused(office, data)
    assert "Indiquez le nom de ce contact." in page
    assert 'value="079 000 72 02"' in page
    assert page.count('<details class="more-contact" open>') == 1


def test_a_removed_contact_does_not_count_nor_its_errors(office):
    gone = {"contact2_remove": "1", "contact2_phone": "0" * 60}
    job = _created(office.post(URL, THREE | gone))
    assert [name for name, _ in _contacts(job)] == ["Camille Exemple", "Lise Voisine"]
    assert not Person.objects.filter(name="Paul Modèle").exists()


def test_the_form_opens_with_a_single_contact(office):
    page = _page(office, URL)
    assert '<details class="more-contact" open>' not in page
    assert page.count("Ajouter un contact</summary>") == MAX_CONTACTS - 1


def test_the_database_refuses_the_same_person_twice(bureau):
    job = _with(bureau, ("Anne Un", "occupant"), ("Paul Modèle", "autre"))
    person = job.more_contacts.get().person
    with pytest.raises(IntegrityError), transaction.atomic():
        OnsiteContact.objects.create(intervention=job, person=person, role="autre", position=3)


# Corriger ----------------------------------------------------------------------------------------


def test_saving_without_a_change_changes_nothing(office, bureau):
    job = _with(bureau, ("Anne Un", "occupant"), ("Paul Modèle", "autre"), ("Eva Dos", "autre"))
    page = _page(office, _url(job, "update"))
    assert page.count('<details class="more-contact" open>') == 2
    office.post(_url(job, "update"), _sent(office, job))
    before = _contacts(job)
    job.refresh_from_db()
    assert job.version == 1
    assert len(before) == 3
    assert _journal(job) == []


def test_a_contact_added_or_removed_is_in_the_journal(office, bureau):
    job = _with(bureau, ("Anne Un", "autre"), ("Paul Modèle", "concierge"))
    added = _sent(office, job, contact3_name="Eva Dos", contact3_phone="079 000 72 04")
    assert office.post(_url(job, "update"), added).status_code == 302
    assert _journal(job) == [
        ("Paul Modèle (Concierge)", "Paul Modèle (Concierge), Eva Dos (Autre)")
    ]
    removed = _sent(office, job, contact2_remove="1")
    assert office.post(_url(job, "update"), removed).status_code == 302
    assert _contacts(job) == [("Anne Un", "autre"), ("Eva Dos", "autre")]
    assert _journal(job)[-1] == ("Paul Modèle (Concierge), Eva Dos (Autre)", "Eva Dos (Autre)")
    # Le journal garde les noms, jamais un numéro (D-027).
    assert not AuditEntry.objects.filter(new_value__contains="079 000 72 04").exists()


def test_two_people_at_the_same_time(office, bureau):
    """La seconde page est refusée et sa saisie reste ; le contact de la première reste aussi."""
    job = _with(bureau, ("Anne Un", "autre"))
    late = _sent(office, job, contact2_name="Seconde Page")
    first = _sent(office, job, contact2_name="Première Page")
    assert office.post(_url(job, "update"), first).status_code == 302
    response = office.post(_url(job, "update"), late)
    assert response.status_code == 200
    page = html.unescape(response.content.decode())
    assert "a été modifiée par quelqu'un d'autre" in page
    assert 'value="Seconde Page"' in page
    assert _contacts(job)[1] == ("Première Page", "autre")


def test_a_first_contact_changed_by_the_version_before_is_not_shown_twice(office, bureau):
    """D-071 : la version d'avant choisit pour premier contact quelqu'un qui est déjà le deuxième,
    ou l'enlève, sans connaître la table."""
    job = _with(bureau, ("Anne Un", "autre"), ("Paul Modèle", "concierge"), ("Eva Dos", "autre"))
    second = job.more_contacts.first().person
    Intervention.objects.filter(pk=job.pk).update(onsite_contact=second)
    assert [name for name, _ in _contacts(job)] == ["Paul Modèle", "Eva Dos"]
    Intervention.objects.filter(pk=job.pk).update(onsite_contact=None, onsite_contact_role="")
    assert "Le technicien ne verra ni nom ni téléphone." not in _page(office, _url(job))
    # La prochaine correction remet tout en ordre.
    changed = _sent(office, job, description="Autre texte.")
    assert office.post(_url(job, "update"), changed).status_code == 302
    job.refresh_from_db()
    assert job.onsite_contact == second
    assert [more.person.name for more in job.more_contacts.all()] == ["Eva Dos"]


# Retrouver ---------------------------------------------------------------------------------------


def test_search_and_the_person_sheet_find_every_contact(office, bureau):
    job = _with(bureau, ("Anne Un", "autre"), ("Zoé Quelconque", "autre"))
    factories.intervention(bureau)
    person = Person.objects.get(name="Zoé Quelconque")
    found = tracking.filter_interventions(
        Intervention.objects.all(), {"etat": tracking.ALL, "q": "quelconque"}
    )
    assert list(found) == [job]
    page = _page(office, reverse("directory:person", args=[person.pk]))
    assert "Interventions (1)" in page
    assert job.number in page
    assert _page(office, f"{reverse('billing:tracking')}?personne={person.pk}").count(job.number)


def test_a_person_still_a_contact_cannot_be_removed(office, bureau):
    _with(bureau, ("Anne Un", "autre"), ("Paul Modèle", "autre"))
    person = Person.objects.get(name="Paul Modèle")
    assert Removal(person).kept == "1 contact sur place"
    office.post(reverse("directory:person_remove", args=[person.pk]))
    assert Person.objects.filter(pk=person.pk).exists()


def test_erased_details_leave_every_screen(office, bureau):
    job = _with(bureau, ("Anne Un", "autre"), ("Paul Modèle", "autre"))
    person = Person.objects.get(name="Paul Modèle")
    Person.objects.filter(pk=person.pk).update(phone="079 000 72 09")
    assert "079 000 72 09" in _page(office, _url(job))
    person.refresh_from_db()
    directory.erase_person_details(person, actor=bureau)
    page = _page(office, _url(job))
    assert "079 000 72 09" not in page
    assert "Paul Modèle" in page


def test_the_list_keeps_the_first_and_counts_the_others(office, bureau):
    _with(bureau, ("Anne Un", "autre"), ("Paul Modèle", "autre"), ("Eva Dos", "autre"))
    page = _page(office, reverse("interventions:list"))
    assert "Anne Un" in page
    assert "Paul Modèle" not in page
    assert '+ 2<span class="visually-hidden"> autres contacts</span>' in page


# L'occupant encore noté (D-782) ------------------------------------------------------------------


def _home(actor, name):
    home = factories.location(designation="31")
    noted = factories.person(name)
    day = timezone.localdate() - timedelta(days=400)
    directory.record_occupant(location=home, person=noted, start_date=day, actor=actor)
    return home, noted


def test_the_occupant_question_is_about_the_contact_who_lives_there(office, bureau):
    home, _ = _home(bureau, "Mme Ancienne Modèle")
    job = _with(bureau, ("Paul Gérant", "autre"), ("M. Nouveau", "occupant"), location_=home)
    assert "M. Nouveau y habite maintenant" in _page(office, _url(job))
    noted = occupants.still_noted(job)
    answer = {"vu": occupants.seen(job, noted), "reponse": "habite"}
    answer["start_date"] = timezone.localdate().isoformat()
    assert office.post(_url(job, "occupant"), answer).status_code == 302
    assert directory.current_occupancy(home).person.name == "M. Nouveau"


def test_no_question_when_the_noted_occupant_is_a_contact_too(bureau):
    home, noted = _home(bureau, "Mme Ancienne Modèle")
    job = _with(bureau, ("M. Conjoint", "occupant"), location_=home)
    assert occupants.still_noted(job) is not None
    OnsiteContact.objects.create(intervention=job, person=noted, role="occupant", position=2)
    assert occupants.still_noted(Intervention.objects.get(pk=job.pk)) is None


# Un bon rattaché, puis détaché (D-747) ------------------------------------------------------------


def test_the_contact_of_a_bon_leaves_the_others_in_place(bureau):
    job = _with(bureau, ("Anne Un", "autre"), ("Paul Modèle", "concierge"))
    former = job.onsite_contact
    said = {"phone": "079 000 72 05", "role": "occupant", "actor": bureau}
    # Déjà un des contacts : rien ne change.
    services.set_onsite_contact(job, name="Paul Modèle", **said)
    assert [name for name, _ in _contacts(job)] == ["Anne Un", "Paul Modèle"]
    after = services.set_onsite_contact(job, name="Lue Sur Le Bon", **said)
    assert [name for name, _ in _contacts(job)] == ["Lue Sur Le Bon", "Paul Modèle"]
    services.take_back(job, contact=(after.onsite_contact, former, "autre"), actor=bureau)
    assert _contacts(job) == [("Anne Un", "autre"), ("Paul Modèle", "concierge")]


def test_a_bon_taken_back_never_leaves_an_empty_first_place(bureau):
    job = _with(bureau, ("Lue Sur Le Bon", "occupant"), ("Paul Modèle", "concierge"))
    services.take_back(job, contact=(job.onsite_contact, None, ""), actor=bureau)
    job.refresh_from_db()
    assert job.onsite_contact.name == "Paul Modèle"
    assert not job.more_contacts.exists()
    # Celui d'avant, remis entre-temps parmi les suivants, n'y est plus deux fois.
    given, former = factories.person("Autre Lue"), job.onsite_contact
    Intervention.objects.filter(pk=job.pk).update(onsite_contact=given)
    OnsiteContact.objects.create(intervention=job, person=former, role="autre", position=2)
    services.take_back(job, contact=(given, former, "concierge"), actor=bureau)
    assert _contacts(job) == [("Paul Modèle", "concierge")]
    assert not OnsiteContact.objects.exists()


# Sélecteurs --------------------------------------------------------------------------------------


def test_each_contact_has_its_own_picker(office):
    known = factories.person("Paul Modèle")
    suggested = reverse("directory:suggest", args=["personnes"])
    page = _page(office, f"{suggested}?prefixe=contact3&contact3_name=Paul+Mod")
    assert f"prefixe=contact3&id={known.pk}" in page
    assert 'hx-target="#picker-contact3"' in page
    chosen = reverse("directory:choose", args=["personnes"])
    page = _page(office, f"{chosen}?prefixe=contact3&id={known.pk}")
    assert f'name="contact3_id" value="{known.pk}"' in page
    for unknown in ("contact1", "contact6", "contact2_id"):
        assert office.get(f"{chosen}?prefixe={unknown}&id={known.pk}").status_code == 404


# Terrain -----------------------------------------------------------------------------------------


def _planned(bureau, worker, *people):
    today = timezone.localdate()
    return factories.planned(bureau, [worker], today, intervention_=_with(bureau, *people))


def test_the_technician_can_call_each_contact_of_a_job_of_theirs_only(
    login_client, bureau, technicien, technicien_b
):
    job = _planned(bureau, technicien, ("Anne Un", "occupant"), ("Paul Modèle", "concierge"))
    Person.objects.filter(name="Paul Modèle").update(phone="079 000 72 02")
    job.location.building.concierge = Person.objects.get(name="Paul Modèle")
    job.location.building.save()
    page = _page(login_client(technicien), _url(job, space="field"))
    assert "Contact occupant" in page
    assert "Contact concierge" in page
    assert page.count('href="tel:') == 2
    assert page.count("Paul Modèle") == 2  # sa carte et son bouton : pas une seconde fois concierge
    assert page.count("Personne sur place ?") == 1
    other = login_client(technicien_b)
    assert other.get(_url(job, space="field")).status_code == 404
    for url in (_url(job), _url(job, "update"), URL):
        assert other.get(url).status_code == 403
    chosen = reverse("directory:choose", args=["personnes"])
    assert other.get(f"{chosen}?prefixe=contact2").status_code == 403
    assert "Paul Modèle" not in _page(other, reverse("home"))
