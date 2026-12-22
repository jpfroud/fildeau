"""Contrat de non-régression des recherches de listes (lot F8, T009, revue technique R6).

Écrit avant de toucher aux prédicats : chaque liste trouve au moins ce qu'elle trouvait.
Listes d'interventions qui cherchent avec ``tracking.searched`` ou le suivi (demandes, suivi,
à facturer, à reprogrammer, à planifier, rattachement d'un bon), liste des employés et liste
des bons reçus. Les assertions sont des inclusions : une recherche peut trouver davantage
(objet, description, accents ignorés), jamais moins. Seule exception voulue : « Demandes » ne
montre plus que ce qui n'est pas encore planifié (décision 27 du plan du bureau, 22.12.2026) ;
le reste se cherche dans « Suivi ». Données fictives seulement.
"""

import re
from datetime import date

import pytest
from django.urls import reverse

from apps.directory.models import Occupancy
from apps.interventions.models import Intervention, Status
from apps.staff.models import Employee
from tests import factories

pytestmark = pytest.mark.django_db

RADIO = re.compile(r'name="demande" value="([^"]+)"')


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def world(bureau):
    """Quatre interventions du même lieu, une par liste à état, avec ce que l'on cherche."""
    requester = factories.requester("Régie Hélvétia Gérances")
    building = factories.building(street="Avenue des Pins", number="12")
    location = factories.location(building)
    contact = factories.person("Dominique Contact")
    current = factories.person("Noé Courant")
    past = factories.person("Camille Ancienne")
    Occupancy.objects.create(location=location, person=current, start_date=date(2025, 1, 1))
    Occupancy.objects.create(
        location=location, person=past, start_date=date(2019, 1, 1), end_date=date(2024, 6, 30)
    )

    def make(status):
        intervention = factories.intervention(
            bureau,
            requester_=requester,
            location_=location,
            onsite_contact=contact,
            onsite_contact_role="concierge",
            work_order_ref="BT-4242",
        )
        if status != Status.A_PLANIFIER:
            factories.force_status(intervention, status)
        return intervention.number

    world = {
        "plan": make(Status.A_PLANIFIER),
        "done": make(Status.TERMINEE),
        "again": make(Status.A_POURSUIVRE),
        "billed": make(Status.FACTUREE),
    }
    # Une intervention ailleurs, que rien de ce qui est cherché ne doit ramener.
    world["elsewhere"] = factories.intervention(
        bureau,
        requester_=factories.requester("Autre Régie"),
        location_=factories.location(factories.building(street="Rue Basse", number="3")),
    ).number
    return world


EVERYTHING = ("plan", "done", "again", "billed")
# (nom, adresse, paramètres en plus, interventions de la liste parmi celles du monde).
LISTS = [
    # « Demandes » et « À planifier » : un seul onglet (décision 27), la même liste.
    ("à planifier", "interventions:list", {}, ("plan",)),
    ("suivi", "billing:tracking", {"etat": "toutes"}, EVERYTHING),
    ("à facturer", "billing:to_invoice", {}, ("done",)),
    ("à reprogrammer", "billing:to_reschedule", {}, ("again",)),
    ("rattachement d'un bon", "intake:attach", {}, EVERYTHING),
]
# Ce que ces listes trouvaient avant le lot F8 (``tracking._search``) : références par un
# morceau, sans casse ; demandeur, contact, occupants actuels et anciens, adresse par début
# de mot, accents et abréviations des rues ignorés, mots dans le désordre.
TYPED = [
    "BT-4242",
    "bt-4242",
    "4242",
    "helvetia",
    "Hélvétia",
    "gerances helvetia",
    "dominique",
    "noe",
    "camille",
    "av des pins",
    "pins 12",
]


def _found(client, name, params, typed) -> set[str]:
    if name == "intake:attach":
        # Bon encore à traiter et avec un fichier (seul un tel bon se rattache, FR-019).
        order = factories.received_order(file="intake/bon-fictif.pdf")
        response = client.get(reverse(name, args=[order.pk]), {**params, "q": typed})
        assert response.status_code == 200
        return set(RADIO.findall(response.content.decode()))
    response = client.get(reverse(name), {**params, "q": typed})
    assert response.status_code == 200
    page = response.content.decode()
    detail = reverse("interventions:detail", args=["0000-0000"]).split("0000-0000")[0]
    return set(re.findall(rf'href="{re.escape(detail)}(\d{{4}}-\d{{4,}})/"', page))


@pytest.mark.parametrize(("label", "name", "params", "keys"), LISTS, ids=[i[0] for i in LISTS])
@pytest.mark.parametrize("typed", TYPED)
def test_each_list_still_finds_what_it_found(office, world, label, name, params, keys, typed):
    found = _found(office, name, params, typed)
    expected = {world[key] for key in keys}
    assert expected <= found, (label, typed)
    assert world["elsewhere"] not in found, (label, typed)


@pytest.mark.parametrize(("label", "name", "params", "keys"), LISTS, ids=[i[0] for i in LISTS])
def test_each_list_still_finds_by_number(office, world, label, name, params, keys):
    for key in keys:
        assert world[key] in _found(office, name, params, world[key]), (label, key)


def test_invoice_reference_by_a_part(office, world):
    Intervention.objects.filter(number=world["billed"]).update(invoice_ref="FA-7777")
    # Une facturée n'est plus dans « Demandes » (décision 27) : le Suivi la trouve.
    assert world["billed"] in _found(office, "billing:tracking", {"etat": "toutes"}, "fa-77")
    assert world["billed"] not in _found(office, "interventions:list", {}, "fa-77")


# Employés --------------------------------------------------------------------------------


@pytest.fixture
def staff(make_user):
    helene = make_user("helene.e", role="technicien", first_name="Hélène", last_name="Évêque")
    Employee.objects.filter(user=helene).update(job_title="Monteuse sanitaire")
    former = make_user(
        "ines.a", role="technicien", first_name="Inès", last_name="Ancienne", is_active=False
    )
    Employee.objects.filter(user=former).update(job_title="Apprentie")
    return {"helene": helene, "former": former}


def _employees(client, typed) -> str:
    response = client.get(reverse("staff:list"), {"q": typed})
    assert response.status_code == 200
    return response.content.decode()


@pytest.mark.parametrize("typed", ["Hél", "hél", "ène", "Évê", "monteuse", "sanit", "hél mont"])
def test_employee_list_still_finds_what_it_found(login_client, bureau, staff, typed):
    assert staff["helene"].display_name in _employees(login_client(bureau), typed)


def test_employee_list_rights_are_kept(login_client, bureau, direction, staff):
    # Le Bureau ne voit jamais un compte désactivé, ni ne cherche par identifiant.
    assert staff["former"].display_name not in _employees(login_client(bureau), "ancienne")
    assert staff["helene"].display_name not in _employees(login_client(bureau), "helene.e")
    # La Direction voit tout le monde et cherche aussi par identifiant.
    assert staff["former"].display_name in _employees(login_client(direction), "ancienne")
    assert staff["helene"].display_name in _employees(login_client(direction), "helene.e")


# Bons reçus ------------------------------------------------------------------------------


@pytest.fixture
def order():
    return factories.received_order(
        sender="bons@regie-exemple.test",
        sender_name="Régie Exemple",
        subject="Bon n° 77 – Fuite",
        original_name="scan-bon-77.pdf",
        proposed_reference="R-5512",
        proposed_street="Rue de l'Église",
        proposed_city="Exempleville",
        proposed_requester=factories.requester("Gérance Témoin"),
    )


@pytest.mark.parametrize(
    "typed",
    [
        "regie-exemple",
        "Régie Ex",
        "Bon n° 77",
        "scan-bon",
        "R-5512",
        "l'Église",
        "Exempleville",
        "Gérance Tém",
    ],
)
def test_received_orders_still_found(office, order, typed):
    response = office.get(reverse("intake:inbox"), {"q": typed})
    assert response.status_code == 200
    assert reverse("intake:detail", args=[order.pk]) in response.content.decode(), typed


def test_received_orders_search_keeps_the_state(office, order):
    page = office.get(reverse("intake:inbox"), {"etat": "traites", "q": "R-5512"})
    assert reverse("intake:detail", args=[order.pk]) not in page.content.decode()
