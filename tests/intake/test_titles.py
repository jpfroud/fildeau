"""Titre proposé pour un bon (recette du 22.12.2026, R03-3, R03-4, D-750) : le technicien le lit en
gros, il dit le travail ; jamais la régie, une personne, une adresse ni un prix. Noms inventés.
"""

import re
import time

import pytest
from django.urls import reverse
from django.utils.html import escape

from apps.intake.models import ReceivedOrder, Source
from apps.intake.titles import proposed_title
from apps.intake.views import initial_for
from tests import factories

from . import samples

pytestmark = pytest.mark.django_db


def _order(subject="", **fields):
    values = {"source": Source.EMAIL, "sender": "gerance@regie-fictive.test"}
    values["sender_name"] = "Régie Fictive SA"
    return ReceivedOrder(subject=subject, **values | fields)


@pytest.mark.parametrize(
    ("subject", "title"),
    [
        ("Fuite sous l'évier", "Fuite sous l'évier"),
        ("RE: TR : Fwd: Fuite sous l'évier", "Fuite sous l'évier"),
        ("Tr : URGENT - fuite importante", "Fuite importante"),
        ("Réf. BT-12 : Fuite sous l'évier", "Fuite sous l'évier"),
        ("Ordre de travaux n° 456789 : remplacement du boiler", "Remplacement du boiler"),
        ("Retour : chauffage", "Retour, chauffage"),
        (
            "Porte du garage bloquée, Rue des Essais 12, 1000 Exempleville",
            "Porte du garage bloquée",
        ),
        ("Fuite chez Mme Lou Fictif", "Fuite"),
        ("Robinet cassé - budget max. CHF 450.-", "Robinet cassé"),
        ("WC bouché au 3e étage", "WC bouché au 3e étage"),
        # Rien ne dit le travail : rien n'est proposé, le bureau écrit le titre.
        ("Régie Fictive - Bon de travail BT-12 - Rue des Essais 9 - budget max. CHF 450.-", ""),
        ("Mandat 4711 / Régie Fictive SA / Mme Jo Fictif", ""),
        ("Bon de travail n° BT-12", ""),
        ("Demande d'intervention", ""),
        ("Rdv", ""),
        ("TR: BT-12", ""),
        ("Votre visite du 12.03.2026 à 14h30", ""),
        ("", ""),
    ],
)
def test_the_subject_gives_the_work_or_nothing(subject, title):
    order = _order(subject, proposed_reference="BT-12")
    assert proposed_title(order) == title
    assert initial_for(order).get("subject", "") == title


def test_the_problem_comes_before_the_subject():
    """R03-4 : « Bon de travail n° … » en objet, le travail est dans le PDF."""
    order = _order(
        "Bon de travail n° BT-12",
        proposed_reference="BT-12",
        proposed_problem="Chauffe-eau en panne. Plus d'eau chaude depuis hier.",
    )
    assert proposed_title(order) == "Chauffe-eau en panne"


@pytest.mark.parametrize(
    "subject",
    [
        "Régie Fictive SA : fuite au garage",
        "Fuite au garage (Régie Fictive)",
        "Fuite au garage / gérance Fictive",
        "Fuite au garage, facture à la Régie Fictive",
    ],
)
def test_the_regie_is_never_in_the_title(subject):
    """Même sans régie connue au répertoire : l'expéditeur suffit pour reconnaître son nom."""
    title = proposed_title(_order(subject))
    assert "ictive" not in title and "égie" not in title and title == "Fuite au garage"


def test_a_known_regie_is_removed_whatever_its_writing():
    regie = factories.requester("Gérance du Bosquet SA")
    order = _order("Gérance du Bosquet - volet cassé", sender="", sender_name="")
    order.proposed_requester = regie
    assert proposed_title(order) == "Volet cassé"


def test_the_people_read_on_the_bon_are_removed():
    order = _order(
        "Fictif Lou, fuite salle de bain", proposed_contact_name="Mme Lou Fictif", sender_name=""
    )
    assert proposed_title(order) == "Fuite salle de bain"


def test_a_long_title_is_cut_between_two_words():
    subject = "Fuite " + " ".join(["importante"] * 12)
    short = proposed_title(_order(subject))
    assert len(short) <= 80 and subject.startswith(short) and short.endswith("importante")


@pytest.mark.parametrize(
    "piece",
    [
        "x" * 50_000,
        "a - " * 12_500,
        "12." * 16_000,
        "de " * 16_000,
        "1 " * 25_000,
        "fr 1" * 12_000,
        "fuite " + "a la " * 100 + "x",
        "fuite " + "a la " * 10_000 + "x",
        "a-z" * 16_000,
    ],
)
def test_an_endless_subject_is_read_quickly(piece):
    started = time.monotonic()
    proposed_title(_order(piece))
    assert time.monotonic() - started < 2.0


@pytest.mark.parametrize(
    ("fields", "title"),
    [
        (
            {
                "proposed_street": "Rue des Essais",
                "proposed_number": "4",
                "proposed_postal_code": "1000",
                "proposed_city": "Exempleville",
                "proposed_problem": "Fuite sous l'évier.",
            },
            "Rue des Essais 4, 1000 Exempleville",
        ),
        ({"proposed_problem": "Fuite sous l'évier. Merci."}, "Fuite sous l'évier"),
        ({}, "Tache au plafond"),
    ],
)
def test_the_name_of_a_bon_is_its_address_then_its_problem(fields, title):
    """R03-4 : dans la liste, l'objet de l'e-mail seulement s'il n'y a rien de mieux."""
    order = _order("Tache au plafond", original_name="photo.jpg", **fields)
    assert order.title == title


def test_the_list_says_the_problem_who_and_the_reference_once(login_client, bureau, regie):
    """R01-15, R01-19 : le problème, le locataire, la régie et la référence entière ; l'adresse
    une seule fois."""
    factories.received_order(
        source=Source.EMAIL,
        subject="Bon de travail",
        proposed_requester=regie,
        proposed_reference="BT-2026-04711-EXEMPLE-LONG",
        proposed_street="Rue des Essais",
        proposed_number="4",
        proposed_contact_name="Mme Lou Fictif",
        proposed_problem="Fuite sous l'évier. Merci.",
    )
    page = login_client(bureau).get(reverse("intake:inbox")).content.decode()
    row = page[page.index("<tbody>") : page.index("</tbody>")]
    # Le nom lu de la corbeille (D-867) redit le bon : il n'est pas écrit sur la ligne.
    row = re.sub(r'<a class="row-trash .*?</a>', "", row, flags=re.S)
    assert row.count("Rue des Essais 4") == 1
    assert escape("Fuite sous l'évier") in row and "Mme Lou Fictif" in row and samples.REGIE in row
    assert "réf. BT-2026-04711-EXEMPLE-LONG</span>" in row
