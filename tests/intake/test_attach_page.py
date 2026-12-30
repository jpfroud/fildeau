"""« Rattacher » et titre d'un bon (décision 25 du plan commun, D-750) : le bon reste sous les yeux
pendant le choix, les interventions sont en groupes titrés, et le titre d'un bon est son adresse,
sinon le problème, sinon l'objet du message, sinon le nom du fichier. Recette du 22.12.2026 (R06-3
à R06-6, D-747, D-749) : le contact du bon, le jour du travail et l'ouvrier, une liste coupée qui
le dit. Données fictives.
"""

from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.intake import candidates
from apps.intake.models import OrderStatus, ReceivedOrder, Source
from apps.interventions.models import Intervention, OnsiteContact
from tests import factories

from . import samples

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.mark.parametrize(
    ("fields", "title"),
    [
        ({"subject": "Fuite au 3e", "original_name": "bon.pdf"}, "Fuite au 3e"),
        # L'adresse avant l'objet (R03-4, D-750 ; remplace D-441).
        (
            {"proposed_street": "Rue des Essais", "proposed_number": "4", "subject": "Fuite"},
            "Rue des Essais 4",
        ),
        ({"proposed_problem": "Évier bouché.", "subject": "Bon de travail"}, "Évier bouché"),
        ({"original_name": "bon.pdf"}, "bon.pdf"),
        ({"subject": "   ", "original_name": "bon.pdf"}, "bon.pdf"),
    ],
)
def test_title_address_then_problem_then_subject_then_file(fields, title):
    assert ReceivedOrder(source=Source.EMAIL, **fields).title == title


@pytest.mark.parametrize(
    ("subject", "title"),
    [
        ("Réf. BT-12 : Fuite sous l'évier", "Fuite sous l'évier"),
        ("BT-12 Fuite sous l'évier", "Fuite sous l'évier"),
        ("Fuite (réf BT-12)", "Fuite"),
        ("N° BT-12 - Robinet", "Robinet"),
        # Seulement la référence : le nom du fichier prend la place.
        ("BT-12", "bon.pdf"),
    ],
)
def test_the_subject_loses_the_reference_written_apart(subject, title):
    order = ReceivedOrder(
        source=Source.EMAIL,
        subject=subject,
        proposed_reference="BT-12",
        original_name="bon.pdf",
    )
    assert order.title == title


def test_title_without_anything():
    assert ReceivedOrder(source=Source.EMAIL).title == "E-mail sans objet"
    assert ReceivedOrder(pk=7, source=Source.DEPOT).title == "Bon 7"


def test_the_bon_stays_in_view_while_choosing(office, deposit, regie, bureau):
    order = deposit()
    ReceivedOrder.objects.filter(pk=order.pk).update(
        subject="Fuite au 3e", proposed_requester=regie, proposed_reference="BT-12"
    )
    factories.intervention(bureau)
    page = office.get(reverse("intake:attach", args=[order.pk])).content.decode()
    card = page[page.index('<aside class="card attach-order"') : page.index("</aside>")]
    assert order.proposed_address in card and regie.name in card and "BT-12" in card
    assert reverse("intake:file", args=[order.pk]) in card


def test_three_titled_groups_in_order(office, deposit, regie, bureau):
    order = deposit()
    building = factories.building(samples.STREET, samples.NUMBER, samples.POSTAL_CODE, samples.CITY)
    ReceivedOrder.objects.filter(pk=order.pk).update(
        proposed_building=building, proposed_requester=regie
    )
    other = factories.intervention(bureau)
    same_regie = factories.intervention(bureau, requester_=regie)
    # Même immeuble et même régie : dans « Même immeuble » seulement.
    both = factories.intervention(bureau, regie, location_=factories.location(building))
    page = office.get(reverse("intake:attach", args=[order.pk])).content.decode()
    titles = ("Même immeuble", "Même régie", "Autres interventions")
    heads = [page.index(f">{title}</h3>") for title in titles]
    assert heads == sorted(heads)
    assert heads[0] < page.index(both.number) < heads[1]
    assert heads[1] < page.index(same_regie.number) < heads[2] < page.index(other.number)
    assert page.count(f'value="{both.number}"') == 1


def test_an_empty_group_is_not_shown(office, deposit, bureau):
    # Une autre régie : celle du bon, ajoutée depuis au répertoire, serait reconnue (D-751).
    order = deposit()
    factories.intervention(bureau, factories.requester("Gérance Autre"))
    page = office.get(reverse("intake:attach", args=[order.pk])).content.decode()
    assert ">Autres interventions</h3>" in page
    assert ">Même immeuble</h3>" not in page and ">Même régie</h3>" not in page


# Recette du 22.12.2026 ------------------------------------------------------------------------


@pytest.fixture
def read_order(deposit):
    """Un bon qui nomme son locataire, son étage et le problème."""
    order = deposit()
    ReceivedOrder.objects.filter(pk=order.pk).update(
        proposed_contact_name="M. Quatuor Modèle",
        proposed_contact_role="occupant",
        proposed_contact_phone="078 000 71 04",
        proposed_floor="4e",
        proposed_problem="Robinet de la cuisine à remplacer.",
    )
    return order


def _attach(client, order, number, **data):
    return client.post(reverse("intake:attach", args=[order.pk]), {"demande": number} | data)


def test_the_card_says_the_problem_the_tenant_and_the_floor(office, read_order, bureau):
    """R06-4 : de quoi reconnaître la bonne intervention sans ouvrir le bon."""
    factories.intervention(bureau)
    page = office.get(reverse("intake:attach", args=[read_order.pk])).content.decode()
    card = page[page.index('<aside class="card attach-order"') : page.index("</aside>")]
    assert "Robinet de la cuisine à remplacer." in card and "<dd>4e</dd>" in card
    assert "Ajouter le contact du bon : M. Quatuor Modèle, 078 000 71 04" in card
    assert 'name="add_contact"' in card and " checked" in card


def test_the_contact_of_the_bon_joins_an_intervention_without_one(office, read_order, bureau):
    """R06-3 : le technicien arrivait sans savoir qui l'attend, alors que le bon le dit."""
    job = factories.intervention(bureau)
    response = _attach(office, read_order, job.number, add_contact="on")
    assert response["Location"] == reverse("interventions:detail", args=[job.number])
    job.refresh_from_db()
    assert job.onsite_contact.name == "M. Quatuor Modèle"
    assert job.onsite_contact.phone == "078 000 71 04" and job.onsite_contact_role == "occupant"


def test_an_unchecked_box_adds_nobody(office, read_order, bureau):
    job = factories.intervention(bureau)
    _attach(office, read_order, job.number)
    job.refresh_from_db()
    assert job.onsite_contact is None


def test_another_contact_is_never_replaced_without_a_choice(office, read_order, bureau):
    person = factories.person("Mme Quinte Modèle-Exemple", "078 000 71 05")
    job = factories.intervention(bureau, onsite_contact=person, onsite_contact_role="occupant")
    response = _attach(office, read_order, job.number, add_contact="on")
    page = response.content.decode()
    read_order.refresh_from_db()
    assert response.status_code == 200 and read_order.is_open
    assert f"L'intervention {job.number} a déjà un contact sur place." in page
    assert "Garder Mme Quinte Modèle-Exemple, 078 000 71 05" in page
    assert "Mettre M. Quatuor Modèle, 078 000 71 04, lu sur le bon" in page
    # Le choix de l'intervention est resté.
    assert f">Rattacher à {job.number}</button>" in page
    answer = {"add_contact": "on", "contact_for": job.number, "contact_choice": "garder"}
    _attach(office, read_order, job.number, **answer)
    job.refresh_from_db()
    assert job.onsite_contact == person
    assert job.attachments.filter(removed_at=None).count() == 1


def test_the_other_contact_is_replaced_when_chosen(office, read_order, bureau):
    person = factories.person("Mme Quinte Modèle-Exemple")
    job = factories.intervention(bureau, onsite_contact=person, onsite_contact_role="occupant")
    answer = {"add_contact": "on", "contact_for": job.number, "contact_choice": "remplacer"}
    _attach(office, read_order, job.number, **answer)
    job.refresh_from_db()
    assert job.onsite_contact.name == "M. Quatuor Modèle"


def test_an_answer_for_another_intervention_does_not_count(office, read_order, bureau):
    person = factories.person("Mme Quinte Modèle-Exemple")
    job = factories.intervention(bureau, onsite_contact=person, onsite_contact_role="occupant")
    answer = {"add_contact": "on", "contact_for": "2026-9999", "contact_choice": "remplacer"}
    assert "Lequel garder ?" in _attach(office, read_order, job.number, **answer).content.decode()
    job.refresh_from_db()
    assert job.onsite_contact == person


def test_the_same_person_asks_nothing(office, read_order, bureau):
    person = factories.person("Quatuor Modèle", phone="")
    job = factories.intervention(bureau, onsite_contact=person, onsite_contact_role="occupant")
    assert _attach(office, read_order, job.number, add_contact="on").status_code == 302


def test_the_bon_names_a_later_contact_with_a_civility(office, read_order, bureau):
    """Déjà le deuxième contact, écrit sans « M. » : le premier n'est ni remplacé ni discuté
    (spéc. 023, FR-036)."""
    first, second = factories.person("Anne Un"), factories.person("Quatuor Modèle", phone="")
    job = factories.intervention(bureau, onsite_contact=first, onsite_contact_role="autre")
    OnsiteContact.objects.create(intervention=job, person=second, role="occupant", position=2)
    assert _attach(office, read_order, job.number, add_contact="on").status_code == 302
    job = Intervention.objects.get(pk=job.pk)
    assert [one.person for one in job.contacts] == [first, second]


def _on(job, status, day):
    appointment = {"appointment_start_date": day, "appointment_end_date": day}
    factories.force_status(job, status, appointment_slot="matin", **appointment)


def test_a_row_says_the_day_and_who_goes(bureau, technicien):
    """R06-6 : « Faite le 15.12 · … », « Prévue le 05.01 » ; « Reçue le » à défaut."""
    today = date(2026, 12, 22)
    job = factories.intervention(bureau)
    job.created_at = timezone.make_aware(timezone.datetime(2026, 12, 12, 9, 0))
    assert candidates.day_and_workers(job, today) == "Reçue le 12.12"
    _on(job, "planifiee", date(2027, 1, 5))
    job = Intervention.objects.get(pk=job.pk)
    assert candidates.day_and_workers(job, today) == "Prévue le 05.01"
    job.assignments.create(worker=technicien, assigned_by=bureau)
    _on(job, "terminee", date(2026, 12, 15))
    job = Intervention.objects.get(pk=job.pk)
    assert candidates.day_and_workers(job, today) == f"Faite le 15.12 · {technicien.display_name}"
    # Loin dans le temps, l'année est écrite.
    assert "Faite le 15.12.2026" in candidates.day_and_workers(job, today + timedelta(days=400))


def test_a_cut_group_says_it_and_hides_no_other(office, deposit, regie, bureau, monkeypatch):
    """R06-5 : la liste s'arrêtait à 30 sans rien dire, et les groupes suivants manquaient."""
    monkeypatch.setattr(candidates, "SHOWN", 2)
    order = deposit()
    building = factories.building(samples.STREET, samples.NUMBER, samples.POSTAL_CODE, samples.CITY)
    ReceivedOrder.objects.filter(pk=order.pk).update(
        proposed_building=building, proposed_requester=regie
    )
    for floor in ("1", "2", "3"):
        place = factories.location(building, floor=floor)
        factories.intervention(bureau, factories.requester(f"Régie {floor} SA"), place)
    same_regie = factories.intervention(bureau, requester_=regie)
    other = factories.intervention(bureau, factories.requester("Régie Autre SA"))
    page = office.get(reverse("intake:attach", args=[order.pk])).content.decode()
    assert "2 sur 3 : cherchez par numéro, adresse ou travail." in page
    assert page.count("cherchez par numéro") == 1
    assert f'value="{same_regie.number}"' in page and f'value="{other.number}"' in page


def test_a_technician_never_attaches_nor_reads_the_contact(login_client, technicien, read_order):
    client = login_client(technicien)
    response = client.get(reverse("intake:attach", args=[read_order.pk]))
    assert response.status_code == 403 and "Quatuor" not in response.content.decode()
    assert _attach(client, read_order, "2026-0001", add_contact="on").status_code == 403
    read_order.refresh_from_db()
    assert read_order.status == OrderStatus.A_TRAITER


def test_a_refused_choice_is_marked_like_the_other_fields(office, deposit, bureau):
    """R06-9 : sans choix, le groupe est marqué refusé et son message lui est lié, pour que le choix
    les fasse partir (règle de ``refused.js``)."""
    order = deposit()
    factories.intervention(bureau)
    sent = {"demande": ""}  # envoyé sans choix (un envoi vide laisse le formulaire non lié)
    page = office.post(reverse("intake:attach", args=[order.pk]), sent).content.decode()
    assert 'intake-pick" aria-invalid="true" aria-describedby="demande-error"' in page
    assert (
        '<div class="errors" id="demande-error"><p>Choisissez l&#x27;intervention.</p></div>'
        in page
    )
