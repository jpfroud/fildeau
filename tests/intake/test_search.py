"""Groupe « Bons reçus » de la recherche globale et liste « Bons reçus » (lot F8, T013).

Une seule règle : chaque mot tapé, dans l'adresse entière, qui est sur place, la régie, la
référence, le problème, l'objet ou l'expéditeur (R01-14, R01-15), accents ignorés. Le groupe cherche
dans tous les bons ; « Voir tout » ouvre la liste sur « Tous », filtrée de même. Données fictives.
"""

from urllib.parse import urlencode

import pytest
from django.urls import reverse

from apps.core import search
from apps.intake.models import ReceivedOrder
from apps.intake.search import searched
from tests import factories

pytestmark = pytest.mark.django_db

INBOX = reverse("intake:inbox")


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _group(user, text):
    return dict(search.providers())["bons"].search(user, text)


@pytest.fixture
def orders():
    return {
        "open": factories.received_order(
            subject="Bon fictif rue de l'Église",
            proposed_requester=factories.requester("Gérance Témoin"),
        ),
        "done": factories.received_order(status="sans_suite", subject="Bon fictif classé"),
        "plain": factories.received_order(subject="Facture fictive sans proposition"),
    }


@pytest.mark.parametrize(("typed", "key"), [("eglise", "open"), ("temoin", "open")])
def test_accents_are_ignored(office, bureau, orders, typed, key):
    page = office.get(INBOX, {"q": typed}).content.decode()
    assert reverse("intake:detail", args=[orders[key].pk]) in page
    assert [hit.url for hit in _group(bureau, typed).hits] == [
        reverse("intake:detail", args=[orders[key].pk])
    ]


def test_an_order_without_proposal_is_found_by_its_subject(bureau, orders):
    (hit,) = _group(bureau, "sans proposition").hits
    assert hit.url == reverse("intake:detail", args=[orders["plain"].pk])


def test_the_group_searches_every_state_like_the_all_view(office, bureau, orders):
    group = _group(bureau, "bon fictif")
    assert group.total == 2
    assert group.more_url == f"{INBOX}?{urlencode({'etat': 'tous', 'q': 'bon fictif'})}"
    page = office.get(INBOX, {"etat": "tous", "q": "bon fictif"}).content.decode()
    for key in ("open", "done"):
        assert reverse("intake:detail", args=[orders[key].pk]) in page, key
    assert "les bons de tous les états, les plus récents d'abord" in page
    assert '<input type="hidden" name="etat" value="tous">' in page
    # La liste par défaut garde ses bons à traiter.
    default = office.get(INBOX, {"q": "bon fictif"}).content.decode()
    assert reverse("intake:detail", args=[orders["done"].pk]) not in default


def test_the_group_counts_like_the_list(bureau):
    for _ in range(12):
        factories.received_order(subject="Bon fictif en série")
    group = _group(bureau, "en série")
    assert group.total == searched(ReceivedOrder.objects.all(), "en série").count() == 12
    assert len(group.hits) == search.SHOWN


def test_a_hit_shows_the_date_and_the_state(bureau, orders):
    (hit,) = _group(bureau, "classé").hits
    assert hit.title == "Bon fictif classé"
    assert hit.detail.startswith("Reçu le ") and hit.detail.endswith("Sans suite")
    assert hit.icon == "i-mail"  # un e-mail sans fichier


def test_the_technician_gets_no_group(technicien, orders):
    assert _group(technicien, "bon fictif") is None


def test_one_query_for_the_group(bureau, orders, django_assert_num_queries):
    with django_assert_num_queries(1):
        _group(bureau, "bon fictif")


@pytest.mark.parametrize(
    "typed",
    [
        "Rue des Essais 97",
        "essais 97",
        "97 rue des essais",
        "1005 exempleville",
        "Lou",
        "Lou Fictif",
        "fictif lou",
        "078 000",
        "0780000008",
        "+41 78 000 00 08",
        "regie temoin",
        "BT-2026-0397",
        "bt 2026",
        "siphon",
        "d'essai siphon",
        "d’essai lou",
    ],
)
def test_a_bon_is_found_by_what_is_read_on_it(office, bureau, typed):
    """R01-14, R01-15 : l'adresse entière, le locataire, son téléphone, la régie, le problème."""
    order = factories.received_order(
        subject="Bon de la semaine",
        proposed_street="Rue des Essais",
        proposed_number="97",
        proposed_postal_code="1005",
        proposed_city="Exempleville",
        proposed_contact_name="Mme Lou Fictif",
        proposed_contact_phone="078 000 00 08",
        read_requester_name="Régie Témoin",
        proposed_reference="BT-2026-0397",
        proposed_problem="Siphon bouché, bon d'essai",
    )
    factories.received_order(subject="Autre bon", proposed_street="Rue des Essais")
    url = reverse("intake:detail", args=[order.pk])
    assert [hit.url for hit in _group(bureau, typed).hits] == [url]
    assert url in office.get(INBOX, {"q": typed}).content.decode()


@pytest.mark.parametrize(
    "typed", ["essais 98", "Lou Modèle", "079 000 00 08", "lou 97 siphone", "s.jpg", "'"]
)
def test_every_typed_word_counts(bureau, typed):
    factories.received_order(
        original_name="bon.jpg",
        proposed_street="Rue des Essais",
        proposed_number="97",
        proposed_contact_name="Mme Lou Fictif",
        proposed_contact_phone="078 000 00 08",
        proposed_problem="Siphon bouché",
    )
    assert _group(bureau, typed) is None
