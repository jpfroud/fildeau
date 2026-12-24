"""Qui appeler pour se faire ouvrir (constat R08-8, D-779).

La demande créée par la tâche de nuit porte l'occupant du jour et son téléphone, comme une demande
notée à la main dans le même logement ; dans une partie commune, le concierge de l'immeuble. Le
formulaire de l'entretien le dit sous « Lieu ». Noms et numéros fictifs.
"""

from datetime import date

import pytest
from django.urls import reverse
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.core.templatetags.texts import tel_href
from apps.directory import services as directory
from apps.interventions.models import ContactRole
from apps.maintenance import generate
from apps.notifications.models import Notification
from tests import factories

pytestmark = pytest.mark.django_db

AUG_1 = date(2027, 8, 1)


@pytest.fixture
def home(bureau):
    """Un logement habité depuis 2026 ; quelqu'un d'autre y est annoncé pour le 15.08.2027."""
    home = factories.location(designation="32", floor="3")
    home.now = factories.person("Mme Camille Modèle", "078 000 91 01")
    home.later = factories.person("M. Futur Modèle", "078 000 91 02")
    for person, day in ((home.now, date(2026, 1, 10)), (home.later, date(2027, 8, 15))):
        directory.record_occupant(location=home, person=person, start_date=day, actor=bureau)
    return home


@pytest.fixture
def cellar(bureau):
    """Une partie commune, dans un immeuble qui a un concierge."""
    building = factories.building(concierge=factories.person("M. Gardien Modèle", "078 000 91 03"))
    return factories.location(building, kind="partie_commune", floor="", designation="Chaufferie")


def _created(bureau, place, **extra):
    factories.maintenance_rule(bureau, place, **extra)
    [job] = generate.run(AUG_1).created
    job.refresh_from_db()
    return job


def test_the_request_carries_the_occupant_of_the_day(login_client, bureau, technicien, home):
    job = _created(bureau, home)
    assert job.onsite_contact == home.now
    assert job.onsite_contact_role == ContactRole.OCCUPANT
    # L'ouvrier à qui on la donne lit le nom et le téléphone, comme pour les autres travaux.
    factories.planned(bureau, [technicien], AUG_1, intervention_=job)
    page = login_client(technicien).get(reverse("field:detail", args=[job.number]))
    text = page.content.decode()
    assert escape(home.now.name) in text and tel_href(home.now.phone) in text
    assert escape(home.later.name) not in text


def test_a_common_part_gives_the_concierge(bureau, cellar):
    job = _created(bureau, cellar)
    assert job.onsite_contact == cellar.building.concierge
    assert job.onsite_contact_role == ContactRole.CONCIERGE


def test_nobody_known_gives_no_contact(bureau):
    empty = _created(bureau, factories.location())
    assert (empty.onsite_contact, empty.onsite_contact_role) == (None, "")


def test_every_missed_visit_gets_the_contact(bureau, home):
    factories.maintenance_rule(bureau, home, every=1, first_due=date(2027, 6, 1))
    created = generate.run(AUG_1).created
    assert len(created) == 3
    assert {job.onsite_contact_id for job in created} == {home.now.pk}


def test_neither_the_alert_nor_the_journal_names_the_occupant(
    bureau, direction, home, django_capture_on_commit_callbacks
):
    with django_capture_on_commit_callbacks(execute=True):
        job = _created(bureau, home)
    texts = [note.text for note in Notification.objects.all()]
    journal = AuditEntry.objects.filter(object_type="intervention", object_id=str(job.pk))
    texts += journal.values_list("new_value", flat=True)
    assert texts and not [text for text in texts if "Modèle" in text or "078" in text]


# Le formulaire le dit sous « Lieu » ---------------------------------------------------------


def _place(client, **params) -> str:
    page = client.get(reverse("maintenance:create"), params).content.decode()
    return page[page.index("<legend>Lieu</legend>") : page.index("<legend>Demandeur</legend>")]


def test_the_form_says_who_will_be_called(login_client, bureau, home, cellar, today):
    office = login_client(bureau)
    lived_in = _place(office, lieu=home.pk)
    assert "l'occupant du jour, aujourd'hui Mme Camille Modèle" in lived_in
    assert "078 000 91 01" in lived_in and "M. Futur Modèle" not in lived_in
    common = _place(office, lieu=cellar.pk)
    assert "le concierge de l'immeuble, M. Gardien Modèle" in common and "078 000 91 03" in common


def test_the_form_says_when_nobody_is_known(login_client, bureau, today):
    office = login_client(bureau)
    home = factories.location()
    nobody = _place(office, lieu=home.pk)
    assert "l'occupant du jour. Personne n'est noté dans ce logement pour l'instant." in nobody
    cave = factories.location(kind="partie_commune", floor="", designation="Cave")
    assert "le concierge de l'immeuble. Aucun n'est noté pour l'instant." in _place(
        office, lieu=cave.pk
    )
    typed = _place(office, nouvelle="1")
    assert "l'occupant du logement, ou le concierge pour une partie commune." in typed


def test_the_change_page_says_it_too(login_client, bureau, home, today):
    rule = factories.maintenance_rule(bureau, home)
    page = login_client(bureau).get(reverse("maintenance:edit", args=[rule.pk])).content.decode()
    assert "l'occupant du jour, aujourd'hui Mme Camille Modèle" in page
