"""« Urgent » écrit sur un bon (R01-6, D-753 ; recette du 22.12.2026). Textes inventés."""

import re
import time

import pytest
from django.urls import reverse

from apps.intake.models import ReceivedOrder
from apps.intake.urgency import is_urgent
from apps.intake.views import initial_for
from apps.intake.words import prepared, work_part
from apps.interventions.models import Intervention, Priority
from tests.interventions.test_create import PHONE_CALL

from . import samples
from .test_emails import receive

BADGE = '<span class="badge urgent">Urgent</span>'


@pytest.mark.parametrize(
    "text",
    [
        "TRÈS URGENT",
        "URGENT – Bon de travail n° BT-2026-0601",
        "Priorité : urgente",
        "URGENT - fuite importante",
        "Fuite d'eau au plafond, c'est urgent.",
        "Merci d'intervenir en urgence chez Mme Lou Fictif.",
        "Merci de passer, si possible en urgence.",
        "À réparer d'urgence",
        "Intervention d'urgence : colonne percée",
        "Demande de dépannage d'urgence",
        "URGENCE - plus d'eau chaude",
        "Il faut venir de toute urgence.",
        "Travaux urgents",
        "Ce n'est pas un devis : c'est la suite de la fuite.\nUrgent : oui",
    ],
)
def test_the_regie_asks_to_come_quickly(text):
    assert is_urgent(prepared(text))


@pytest.mark.parametrize(
    "text",
    [
        "Fuite au salon",
        "Ce n'est pas urgent.",
        "Non urgent",
        "Travail non-urgent, à planifier",
        "Pas très urgent, merci",
        "Rien d'urgent.",
        "Aucune urgence",
        "Urgent : non",
        "En cas d'urgence : 022 000 00 10.",
        "En cas de panne urgente, appelez la permanence.",
        "Si c'est urgent, appelez-nous.",
        "Pour toute intervention urgente, composez le 022 000 00 10",
        "Service d'urgence 24h/24",
        "Numéro d'urgence : 022 000 00 10",
        "Urgence : 022 000 00 10",
        "Urgences 24h/24",
        "L'éclairage d'urgence ne fonctionne plus",
        "La porte de la sortie d'urgence est bloquée",
        "Majoration de 50 % pour les travaux urgents",
        "Priorité : normale / urgente",
        "Priorité : ☐ normale ☐ urgente",
        "Lavabo détergent",
    ],
)
def test_nothing_else_makes_a_bon_urgent(text):
    assert not is_urgent(prepared(text))


def test_general_conditions_never_make_a_bon_urgent():
    text = (
        "Régie Fictive\nProblème : robinet qui goutte\f"
        "Conditions générales\nLe travail est urgent dès sa commande."
    )
    assert is_urgent(prepared(text)) and not is_urgent(prepared(work_part(text)))


@pytest.mark.parametrize("piece", ["urgent ", "pas ", "en urgence si ", "d'urgence ", "urgence"])
def test_an_endless_line_is_read_quickly(piece):
    text = prepared((piece * 50_000)[:50_000])
    started = time.perf_counter()
    is_urgent(text)
    assert time.perf_counter() - started < 1.0


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.mark.django_db
def test_an_urgent_bon_comes_first_and_says_so(office):
    """En tête de la liste avec sa pastille, sur sa fiche, et « Urgente » choisie d'avance."""
    [older] = receive(body="Robinet qui goutte, Rue des Essais 5, 1005 Exempleville", key="1")
    [order] = receive(
        body="Fuite au plafond, Rue des Essais 7, 1005 Exempleville",
        subject="URGENT - fuite",
        key="2",
    )
    assert order.urgent and not older.urgent
    inbox = office.get(reverse("intake:inbox")).content.decode()
    urgent, plain = (reverse("intake:detail", args=[bon.pk]) for bon in (order, older))
    assert inbox.index(urgent) < inbox.index(plain) and inbox.count(BADGE) == 1
    assert "Les bons urgents, puis les plus anciens d'abord." in inbox
    assert BADGE in office.get(urgent).content.decode()
    assert BADGE not in office.get(plain).content.decode()
    form = office.get(reverse("intake:create_request", args=[order.pk])).content.decode()
    assert BADGE in form and "la priorité « Urgente » est choisie" in form
    assert re.search(r'value="urgent"[^>]*(?:selected|checked)', form)
    assert initial_for(older)["priority"] == Priority.NORMAL

    data = PHONE_CALL | {k: v for k, v in initial_for(order).items() if v is not None}
    office.post(reverse("intake:create_request", args=[order.pk]), data)
    assert Intervention.objects.get().priority == Priority.URGENT
    # Traité : la fiche ne crie plus.
    assert BADGE not in office.get(urgent).content.decode()


@pytest.mark.django_db
def test_a_second_email_makes_the_bon_already_received_urgent(office):
    pdf = samples.pdf_attachment()
    [first] = receive(pdf, subject="Bon de travail", key="1")
    assert not first.urgent
    receive(pdf, body="Merci de passer en urgence.", subject="Relance", key="2")
    first.refresh_from_db()
    assert first.urgent


@pytest.mark.django_db
def test_an_urgent_pdf(deposit):
    order = deposit(samples.text_pdf("Régie Fictive", "TRÈS URGENT", "Étage : 2e"))
    assert ReceivedOrder.objects.get(pk=order.pk).urgent
