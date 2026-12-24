"""Plusieurs adresses sur un bon (R01-1, D-742), plusieurs demandes dans un e-mail (R04-7, D-752 ;
recette du 22.12.2026). Personnes, adresses et numéros inventés."""

import re
import threading

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.intake import offered, services
from apps.intake.models import OrderStatus, Problem, ReceivedOrder
from apps.intake.views import initial_for
from apps.interventions.models import Attachment, Intervention
from tests import factories
from tests.interventions.test_create import PHONE_CALL

from . import samples
from .test_emails import jpeg, receive
from .test_services import _request_data

pytestmark = pytest.mark.django_db

FIRST, SECOND = "Rue des Essais 30", "Rue des Essais 31"
TWO = (
    "Bonjour,\nDeux interventions à prévoir :\n"
    f"1) {FIRST}, 1005 Exempleville, 1er étage, Mme Dao Fictif, tél. 078 000 09 11 : évier "
    "bouché.\n"
    f"2) {SECOND}, 1005 Exempleville, 3e étage, M. Eli Fictif, tél. 078 000 09 12 : radiateur "
    "froid.\nMerci"
)
BUILDINGS = (
    "Régie Fictive",
    "Bon de travail n° RM-8830",
    "Immeuble : Rue des Essais 71, 1005 Exempleville",
    "Immeuble : Rue des Essais 73, 1005 Exempleville",
    "Étage : 2e",
    "Problème : contrôler les deux chaufferies.",
)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _url(name, order, **query):
    url = reverse(f"intake:{name}", args=[order.pk])
    return f"{url}?adresse={query['adresse']}" if query else url


def _page(client, name, order, **query) -> str:
    response = client.get(_url(name, order, **query))
    assert response.status_code == 200
    return response.content.decode()


def _sent(order, **extra) -> dict:
    """Le formulaire tel qu'il est proposé, envoyé sans rien changer."""
    data = PHONE_CALL | {
        name: value for name, value in initial_for(order).items() if value is not None
    }
    return data | extra


# Un PDF, plusieurs immeubles (R01-1) -----------------------------------------------------------


def test_each_address_of_a_pdf_in_one_touch(office, deposit):
    order = deposit(samples.text_pdf(*BUILDINGS))
    assert order.proposed_street == "" and len(order.proposed_addresses) == 2
    page = _page(office, "detail", order)
    assert "Plusieurs adresses sur ce bon" in page and "À choisir parmi 2" in page
    form = _page(office, "create_request", order)
    assert 'name="street" value=""' in form
    for rank, number in ((1, "71"), (2, "73")):
        assert f'href="{_url("create_request", order, adresse=rank)}"' in page
        assert reverse("intake:choose_address", args=[order.pk, rank]) in form
        # Sans script : la page revient avec cette adresse, l'étage et le problème inchangés.
        chosen = _page(office, "create_request", order, adresse=rank)
        assert f'name="number" value="{number}"' in chosen
        assert 'name="floor" value="2e"' in chosen and "Contrôler les deux" in chosen
    assert "le garder à traiter" not in form


def test_the_chosen_address_keeps_the_place_already_written(office, deposit):
    order = deposit(samples.text_pdf(*BUILDINGS))
    url = reverse("intake:choose_address", args=[order.pk, 2])
    page = office.get(url, {"floor": "4e", "designation": "gauche"}).content.decode()
    assert 'id="picker-building"' in page and 'name="number" value="73"' in page
    assert 'name="floor" value="4e"' in page and 'name="designation" value="gauche"' in page
    assert "picker-concierge" not in page  # un nouvel immeuble : le concierge écrit reste
    building = factories.building("Rue des Essais", "73", "1005", "Exempleville")
    building.concierge = factories.person("M. Guy Fictif", "079 000 00 60")
    building.save(update_fields=["concierge"])
    page = office.get(url).content.decode()
    assert f'name="building_id" value="{building.pk}"' in page and "M. Guy Fictif" in page


@pytest.mark.parametrize("rank", [0, 3, 99])
def test_an_unknown_rank_is_refused(office, deposit, rank):
    order = deposit(samples.text_pdf(*BUILDINGS))
    assert office.get(reverse("intake:choose_address", args=[order.pk, rank])).status_code == 404
    assert 'name="street" value=""' in _page(office, "create_request", order, adresse=rank)


def test_a_technician_chooses_no_address(login_client, technicien, deposit):
    order = deposit(samples.text_pdf(*BUILDINGS))
    client = login_client(technicien)
    response = client.get(reverse("intake:choose_address", args=[order.pk, 1]))
    assert response.status_code == 403 and b"Rue des Essais" not in response.content


# Un e-mail, plusieurs demandes (R04-7) ----------------------------------------------------------


def test_each_request_of_an_email_has_its_own_person_and_problem(office):
    [order] = receive(body=TWO)
    assert order.has_several_requests and order.proposed_number == "30"
    page = _page(office, "create_request", order)
    assert "2 adresses dans cet e-mail" in page and 'value="Mme Dao Fictif"' in page
    assert "le garder à traiter" in page and re.search(r'name="keep_email"[^>]* checked', page)
    second = _page(office, "create_request", order, adresse=2)
    for value in ("31", "M. Eli Fictif", "078 000 09 12", "3e"):
        assert f'value="{value}"' in second
    assert "radiateur froid" in second and "Dao" not in second.split("</details>")[-1]


def test_the_email_stays_for_the_second_request(office, bureau):
    """Créer la première, garder l'e-mail, créer la seconde : deux interventions, chacune avec son
    bon, puis le texte est effacé."""
    [order] = receive(body=TWO, subject="Deux demandes")
    response = office.post(_url("create_request", order), _sent(order, keep_email="1"))
    first = Intervention.objects.get()
    assert response.status_code == 302 and first.location.building.number == "30"
    order.refresh_from_db()
    assert (order.status, order.message_text) == (OrderStatus.A_TRAITER, TWO)
    assert (order.proposed_number, order.proposed_contact_name) == ("31", "M. Eli Fictif")
    assert offered.number_of(order, 1) == first.number
    taken = ReceivedOrder.objects.get(intervention=first)
    assert (taken.status, taken.problem) == (OrderStatus.DEMANDE, Problem.NO_ATTACHMENT)
    assert (taken.message_text, taken.proposed_contact_name) == ("", "")
    assert taken.proposed_address == f"{FIRST}, 1005 Exempleville"
    page = _page(office, "detail", order)
    assert first.number in page and SECOND in page
    inbox = office.get(reverse("intake:inbox")).content.decode()
    assert f"{SECOND}, 1005 Exempleville" in inbox and FIRST not in inbox
    page = _page(office, "create_request", order)
    assert 'value="M. Eli Fictif"' in page and "le garder à traiter" not in page

    office.post(_url("create_request", order), _sent(order))
    order.refresh_from_db()
    second = Intervention.objects.exclude(pk=first.pk).get()
    assert second.location.building.number == "31" and order.intervention == second
    assert (order.status, order.message_text) == (OrderStatus.DEMANDE, "")
    assert order.proposed_addresses == []
    entries = AuditEntry.objects.filter(action="bon.demand").values_list("new_value", flat=True)
    assert sorted(entries) == sorted([first.number, second.number])


def test_the_second_request_first(office):
    [order] = receive(body=TWO)
    data = _sent(order, number="31", contact_name="M. Eli Fictif", keep_email="1")
    office.post(_url("create_request", order, adresse=2), data)
    order.refresh_from_db()
    assert offered.number_of(order, 2) and not offered.number_of(order, 1)
    assert order.is_open and order.proposed_number == "30"


def test_unticked_the_email_is_done(office):
    [order] = receive(body=TWO)
    office.post(_url("create_request", order), _sent(order))
    order.refresh_from_db()
    assert order.status == OrderStatus.DEMANDE and ReceivedOrder.objects.count() == 1


def test_the_photos_go_with_each_request(bureau, media, django_capture_on_commit_callbacks):
    from tests import files

    [order] = receive(jpeg("a.jpg"), jpeg("b.jpg", (420, 300)), body=TWO)
    with django_capture_on_commit_callbacks(execute=True):
        first, added = services.create_request(
            order, _request_data(), actor=bureau, rank=1, keep=True
        )
    assert [piece.original_name for piece in added] == ["a.jpg", "b.jpg"]
    order.refresh_from_db()
    assert len(order.photos) == 2 and len(files.stored_files(media)) == 4
    with django_capture_on_commit_callbacks(execute=True):
        second, added = services.create_request(order, _request_data(), actor=bureau, rank=2)
    assert len(added) == 2 and Attachment.objects.count() == 4
    assert sorted(files.stored_files(media)) == sorted(
        Attachment.objects.values_list("file", flat=True)
    )


def test_a_refused_document_leaves_no_copy_of_the_photos(bureau, media, monkeypatch):
    from tests import files

    [order] = receive(jpeg("a.jpg"), jpeg("b.jpg", (420, 300)), body=TWO)
    before = sorted(files.stored_files(media))

    def refused(*args, **values):
        raise ValidationError("Document refusé.")

    monkeypatch.setattr(services.attachments, "add_all", refused)
    with pytest.raises(ValidationError):
        services.create_request(order, _request_data(), actor=bureau, rank=1, keep=True)
    assert sorted(files.stored_files(media)) == before and len(before) == 2
    assert Intervention.objects.count() == 0


def test_a_request_already_created_is_never_created_twice(office, bureau, login_client, direction):
    [order] = receive(body=TWO)
    data = _sent(order, keep_email="1")
    office.post(_url("create_request", order, adresse=1), data)
    job = Intervention.objects.get()
    # Le même envoi, une seconde fois : son intervention s'ouvre.
    again = office.post(_url("create_request", order, adresse=1), data)
    assert again.status_code == 302 and again.url.endswith(f"/{job.number}/")
    # Une collègue qui avait écrit autre chose retrouve ce qu'elle a écrit.
    other = login_client(direction).post(
        _url("create_request", order, adresse=1), data | {"description": "Autre texte fictif."}
    )
    page = other.content.decode()
    assert other.status_code == 409 and "Autre texte fictif." in page and job.number in page
    assert Intervention.objects.count() == 1
    assert office.get(_url("create_request", order, adresse=1)).status_code == 302


def test_a_bon_closed_meanwhile_opens_its_intervention(office, monkeypatch):
    """Une collègue crée la dernière demande entre l'ouverture de l'envoi et son verrou : le bon
    est clos, ses adresses sont effacées, et la réponse s'affiche quand même."""
    [order] = receive(body=TWO)
    office.post(_url("create_request", order, adresse=1), _sent(order, keep_email="1"))
    create = services.create_request

    def second(*args, **values):
        create(ReceivedOrder.objects.get(pk=order.pk), *args[1:], **values)
        return create(*args, **values)

    monkeypatch.setattr(services, "create_request", second)
    answer = office.post(_url("create_request", order, adresse=2), _sent(order))
    assert answer.status_code in (302, 409)
    assert ReceivedOrder.objects.get(pk=order.pk).proposed_addresses == []


def test_the_same_page_sent_twice_never_creates_the_next_request(office):
    """Page ouverte sans choisir d'adresse : elle montre la première demande de l'e-mail, et son
    second envoi reste celui de cette demande, jamais de la suivante."""
    [order] = receive(body=TWO)
    page = _page(office, "create_request", order)
    assert '<input type="hidden" name="adresse" value="1">' in page
    data = _sent(order, keep_email="1", adresse="1")
    office.post(_url("create_request", order), data)
    job = Intervention.objects.get()
    again = office.post(_url("create_request", order), data)
    assert again.status_code == 302 and again.url.endswith(f"/{job.number}/")
    assert Intervention.objects.count() == 1
    order.refresh_from_db()
    assert offered.left(order) == 1
    assert '<input type="hidden" name="adresse" value="2">' in _page(
        office, "create_request", order
    )


@pytest.mark.django_db(transaction=True)
def test_two_people_on_the_same_request_at_once(bureau, direction):
    [order] = receive(body=TWO)
    done, refused = [], []
    barrier = threading.Barrier(2, timeout=20)

    def save(actor):
        try:
            data = _request_data()
            barrier.wait()
            done.append(services.create_request(order, data, actor=actor, rank=1, keep=True))
        except Exception as error:  # noqa: BLE001
            refused.append(getattr(error, "code", error))
        finally:
            connection.close()

    threads = [threading.Thread(target=save, args=(actor,)) for actor in (bureau, direction)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert len(done) == 1 and refused == [services.PROCESSED]
    assert Intervention.objects.count() == 1


@pytest.mark.parametrize(
    ("body", "first", "second"),
    [
        (
            f"1) Évier bouché\nMme Dao Fictif, {FIRST}, 1005 Exempleville\n"
            f"2) Radiateur froid\nM. Eli Fictif, {SECOND}, 1005 Exempleville",
            ("Mme Dao Fictif", "Évier bouché"),
            ("M. Eli Fictif", "Radiateur froid"),
        ),
        (
            f"Fuite au salon chez Mme Dao Fictif.\n{FIRST}, 1005 Exempleville\n\n"
            f"WC bouché chez M. Eli Fictif.\n{SECOND}, 1005 Exempleville",
            ("Mme Dao Fictif", "Fuite au salon."),
            ("M. Eli Fictif", "WC bouché."),
        ),
        (
            # Les deux sur une ligne : à qui est le reste, on ne sait pas.
            f"Fuite chez Mme Dao Fictif, {FIRST}, et chez M. Eli Fictif, {SECOND}, 1005 "
            "Exempleville.",
            ("", None),
            ("", None),
        ),
    ],
)
def test_nothing_of_one_request_goes_to_the_other(body, first, second):
    [order] = receive(body=body)
    for rank, (name, problem) in enumerate((first, second), start=1):
        offered.choose(order, rank)
        assert order.proposed_contact_name == name
        if problem is not None:
            assert order.proposed_problem == problem


def test_the_first_intervention_is_no_duplicate_of_the_second_request(office):
    """Une seule référence pour les deux demandes : l'intervention déjà créée n'est pas annoncée
    comme un doublon de celle qui reste."""
    [order] = receive(body=f"Notre référence : BT-2026-0777\n{TWO}")
    assert order.proposed_reference == "BT-2026-0777"
    office.post(_url("create_request", order), _sent(order, keep_email="1"))
    order.refresh_from_db()
    assert order.created_numbers and order.proposed_reference == "BT-2026-0777"
    for name in ("detail", "create_request"):
        page = _page(office, name, order)
        assert "existe déjà" not in page and "Déjà une intervention" not in page
    assert "Déjà reçu" not in office.get(reverse("intake:inbox")).content.decode()
