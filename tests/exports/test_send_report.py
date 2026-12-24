"""« Envoyer le rapport » (rang 9 du plan des manques, D-469).

Le rapport PDF part par le partage du téléphone ou de l'ordinateur ; sans partage de fichiers,
il est téléchargé et un message prérempli s'ouvre (adresse du demandeur, objet). Aucun serveur
d'envoi : la date d'envoi est notée au journal de l'intervention, et la fiche la garde (D-699).
Il ne se propose qu'une fois un passage fini, jamais pour un PDF vide. Bureau et Direction
seulement.
"""

import html
import re
from datetime import date, datetime
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest
from django.urls import resolve, reverse
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.exports import sending
from apps.interventions import visits
from apps.interventions.models import Intervention, Visit, VisitOutcome, VisitProof
from tests import factories

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
SENT = "export.report_sent"


@pytest.fixture
def planned(bureau, technicien):
    return factories.planned(bureau, [technicien], MONDAY, work_order_ref="BT-2026-0101")


@pytest.fixture
def intervention(planned):
    """Un travail fini, avec son compte rendu : le rapport a quelque chose à dire."""
    factories.force_status(planned, "terminee", report="Joint d'essai changé.")
    planned.refresh_from_db()
    return planned


def _sheet(client, intervention) -> str:
    return client.get(reverse("interventions:detail", args=[intervention.number])).content.decode()


def _sent(client, intervention, way="partage"):
    url = reverse("exports:report_sent", args=[intervention.number])
    return client.post(url, {"way": way})


def _attribute(page: str, name: str) -> str:
    found = re.search(rf'{name}="([^"]*)"', page)
    assert found, name
    return html.unescape(found.group(1))


def test_the_route_is_for_the_office_only():
    assert resolve("/interventions/2026-0001/rapport/envoye/").func.access_policy == "office"


@pytest.mark.parametrize(
    ("way", "noted"), [("partage", "par le partage"), ("message", "par un message")]
)
def test_sending_is_noted_in_the_journal(office, intervention, way, noted):
    response = _sent(office, intervention, way)
    assert response.status_code == 204
    entry = AuditEntry.objects.get(action=SENT)
    assert (entry.object_type, entry.object_id, entry.new_value) == (
        "intervention",
        str(intervention.pk),
        noted,
    )


def test_the_journal_of_the_intervention_says_the_report_was_sent(office, intervention):
    _sent(office, intervention, "message")
    page = office.get(reverse("interventions:journal", args=[intervention.number]))
    text = page.content.decode()
    assert "Rapport envoyé" in text
    assert "par un message" in text


def test_an_unknown_way_or_a_reading_records_nothing(office, intervention):
    assert _sent(office, intervention, "fax").status_code == 400
    url = reverse("exports:report_sent", args=[intervention.number])
    read = office.get(url)
    assert (read.status_code, read.content) == (200, b"")
    assert (
        office.post(
            reverse("exports:report_sent", args=["2026-9999"]), {"way": "partage"}
        ).status_code
        == 404
    )
    assert not AuditEntry.objects.filter(action=SENT).exists()


@pytest.mark.parametrize("who", ["technicien", "technicien_b"])
def test_a_technician_is_refused_without_a_journal_entry(login_client, request, who, intervention):
    client = login_client(request.getfixturevalue(who))
    assert _sent(client, intervention).status_code == 403
    url = reverse("exports:report_sent", args=[intervention.number])
    assert client.get(url).status_code == 403
    assert not AuditEntry.objects.filter(action=SENT).exists()


def test_the_office_fiche_offers_to_send_the_report(office, intervention):
    requester = intervention.requester
    requester.email = "secretariat@regie-exemple.test"
    requester.save(update_fields=["email"])
    page = _sheet(office, intervention)
    number, street = intervention.number, intervention.location.building.street_line
    # R20-3 : la régie reconnaît sa référence et la rue ; notre numéro est dans le texte.
    subject = f"Rapport d'intervention, votre réf. BT-2026-0101, {street}"
    assert ">Envoyer le rapport</button>" in page
    assert _attribute(page, "data-send-report") == f"/interventions/{number}/rapport.pdf"
    assert _attribute(page, "data-sent-url") == f"/interventions/{number}/rapport/envoye/"
    assert _attribute(page, "data-file") == f"rapport-{number}.pdf"
    assert _attribute(page, "data-subject") == subject
    text = _attribute(page, "data-text")
    assert f"Voici le rapport de notre intervention, {street}." in text
    assert f"Votre référence : BT-2026-0101\nNotre numéro : {number}" in text
    mailto = urlsplit(_attribute(page, "data-mailto"))
    assert (mailto.scheme, mailto.path) == ("mailto", "secretariat@regie-exemple.test")
    query = parse_qs(mailto.query)
    assert query["subject"] == [subject]
    assert query["body"][0].startswith("Bonjour,\r\n\r\nVoici le rapport")
    assert "+" not in mailto.query  # espaces en %20 : un « + » resterait tel quel (RFC 6068)


def test_without_an_address_the_message_opens_without_a_recipient(office, intervention):
    requester = intervention.requester
    requester.email = ""
    requester.save(update_fields=["email"])
    page = _sheet(office, intervention)
    assert _attribute(page, "data-mailto").startswith("mailto:?subject=")


def test_without_a_reference_the_subject_says_the_street(office, intervention):
    Intervention.objects.filter(pk=intervention.pk).update(work_order_ref="")
    page = _sheet(office, intervention)
    street = intervention.location.building.street_line
    assert _attribute(page, "data-subject") == f"Rapport d'intervention, {street}"
    assert "réf" not in _attribute(page, "data-text")


@pytest.mark.parametrize("status", ["a_planifier", "planifiee", "en_cours", "annulee"])
def test_before_a_visit_is_over_the_report_is_not_offered(office, planned, status):
    """R20-2 : le message s'ouvrait tout de suite, avec un PDF vide."""
    factories.force_status(planned, status, report="Commencé.")
    page = _sheet(office, planned)
    assert "Envoyer le rapport" not in page and sending.EMPTY not in page
    assert page.count(">Rapport PDF</a>") == 2  # le PDF, lui, reste à portée


@pytest.mark.parametrize("status", ["a_poursuivre", "terminee", "facturee", "non_facturable"])
def test_a_finished_visit_offers_the_report(office, planned, status):
    factories.force_status(planned, status, report="Fait.")
    assert "Envoyer le rapport</button>" in _sheet(office, planned)


def test_between_two_days_of_work_the_report_is_offered(office, planned, technicien):
    """« Continue comme prévu » : l'intervention reste planifiée, un passage est enregistré."""
    summary, _ = visits.build_summary(planned)
    Visit.objects.create(
        intervention=planned,
        recorded_by=technicien,
        outcome=VisitOutcome.CONTINUE,
        proof=VisitProof.ABSENT,
        summary=summary.recorded_with("continue", timezone.now()).to_json(),
    )
    assert "Envoyer le rapport</button>" in _sheet(office, planned)


def test_an_empty_report_is_never_offered(office, planned):
    """« Terminée » sans rien de noté : la fiche dit quoi ajouter, au lieu d'envoyer un PDF vide."""
    factories.force_status(planned, "terminee")
    page = _sheet(office, planned)
    assert "Envoyer le rapport</button>" not in page
    assert page.count(html.escape(sending.EMPTY)) == 2  # en haut et dans la carte du téléphone
    Intervention.objects.filter(pk=planned.pk).update(counted_minutes=90)
    page = _sheet(office, planned)
    assert "Envoyer le rapport</button>" in page and html.escape(sending.EMPTY) not in page


def test_the_sheet_keeps_the_last_sending(office, bureau, login_client, direction, intervention):
    """R20-1 : un collègue voit que le rapport est parti, quand, et par qui."""
    assert "Rapport envoyé" not in _sheet(office, intervention)
    at = datetime(2026, 12, 24, 16, 19, tzinfo=ZoneInfo("Europe/Zurich"))
    _sent(office, intervention)
    AuditEntry.objects.filter(action=SENT).update(at=at)
    line = f"Rapport envoyé le 24.12.2026 à 16:19 par {bureau.display_name}"
    colleague = login_client(direction)
    assert _sheet(colleague, intervention).count(line) == 2
    url = reverse("exports:report_sent", args=[intervention.number])
    assert colleague.get(url).content.decode() == line


def test_on_the_phone_the_report_buttons_sit_in_their_own_card(office, intervention):
    """Relecture de la PR 77 : au téléphone, « Envoyer le rapport », « Rapport PDF » et
    « Journal » vont dans la carte « Rapport », après « Compte rendu » ; en haut, la rangée de
    l'ordinateur les garde, cachés au téléphone par la feuille de style. Chaque bouton d'envoi
    nomme sa propre ligne d'état."""
    number = intervention.number
    page = _sheet(office, intervention)
    buttons = re.findall(r"<button [^>]*data-send-report=[^>]*>", page)
    assert len(buttons) == 2
    statuses = [re.search(r'data-status="([^"]+)"', button).group(1) for button in buttons]
    assert statuses == ["envoi-rapport-haut", "envoi-rapport-carte"]
    for status in statuses:
        assert re.search(
            rf'<p class="[^"]*send-report-status[^"]*" id="{status}" role="status"', page
        )
    assert "desk-report" in buttons[0] and "desk-report" not in buttons[1]
    for name in ("data-file", "data-subject", "data-mailto", "data-sent-url"):  # même envoi
        values = {re.search(rf'{name}="([^"]*)"', button).group(1) for button in buttons}
        assert len(values) == 1 and values != {""}, name
    # Sans compte rendu, la carte vide garde le titre pour le lecteur d'écran (décision 29).
    report = page.index('<h2 id="compte-rendu"')
    card = page.index('<section class="phone-report" aria-labelledby="rapport-actions">')
    assert report < card
    inside = page[card : page.index("</section>", card)]
    order = [
        inside.index("Envoyer le rapport"),
        inside.index(f'href="/interventions/{number}/rapport.pdf" data-export>Rapport PDF'),
        inside.index(">Journal</a>"),
    ]
    assert order == sorted(order)
    assert 'name="csrfmiddlewaretoken"' in inside  # noté au journal depuis la carte aussi
