"""« Rattacher » et titre d'un bon (décision 25 du plan commun, D-441) : le bon reste sous les yeux
pendant le choix, les interventions sont en trois groupes titrés, et le titre d'un bon est
l'objet du message, sinon l'adresse, sinon le nom du fichier. Données fictives.
"""

import pytest
from django.urls import reverse

from apps.intake.models import ReceivedOrder, Source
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
        (
            {"proposed_street": "Rue des Essais", "proposed_number": "4", "original_name": "b.pdf"},
            "Rue des Essais 4",
        ),
        ({"original_name": "bon.pdf"}, "bon.pdf"),
        ({"subject": "   ", "original_name": "bon.pdf"}, "bon.pdf"),
    ],
)
def test_title_subject_then_address_then_file(fields, title):
    assert ReceivedOrder(source=Source.EMAIL, **fields).title == title


@pytest.mark.parametrize(
    ("subject", "title"),
    [
        ("Réf. BT-12 : Fuite sous l'évier", "Fuite sous l'évier"),
        ("BT-12 Fuite sous l'évier", "Fuite sous l'évier"),
        ("Fuite (réf BT-12)", "Fuite"),
        ("N° BT-12 - Robinet", "Robinet"),
        # Seulement la référence : l'adresse prend la place.
        ("BT-12", "Rue des Essais 4"),
    ],
)
def test_the_subject_loses_the_reference_written_apart(subject, title):
    order = ReceivedOrder(
        source=Source.EMAIL,
        subject=subject,
        proposed_reference="BT-12",
        proposed_street="Rue des Essais",
        proposed_number="4",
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
    assert "Fuite au 3e" in card and regie.name in card and "BT-12" in card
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
    order = deposit()
    factories.intervention(bureau)
    page = office.get(reverse("intake:attach", args=[order.pk])).content.decode()
    assert ">Autres interventions</h3>" in page
    assert ">Même immeuble</h3>" not in page and ">Même régie</h3>" not in page
