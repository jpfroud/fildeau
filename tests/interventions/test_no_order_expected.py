"""Aucun bon à réclamer (constats R08-3 et R06-7, D-778).

Une demande d'entretien n'a jamais de bon ; une commande arrivée par un e-mail sans pièce jointe
est déjà là : « Sans bon reçu » ne montre ni l'une ni l'autre, et leur fiche le dit au lieu de
« Pas encore reçue ». Régies, adresses et e-mails fictifs.
"""

from datetime import UTC, date, datetime

import pytest
from django.urls import reverse

from apps.interventions.models import Kind
from apps.tables.sources import no_order
from tests import factories

pytestmark = pytest.mark.django_db

SENT = datetime(2026, 12, 21, 23, 30, tzinfo=UTC)  # le 22.12 à 0 h 30, heure suisse


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _by_email(intervention, **extra):
    """« Créer l'intervention » depuis un e-mail sans pièce jointe (D-449)."""
    return factories.received_order(
        status="demande", problem="no_attachment", intervention=intervention, sent_at=SENT, **extra
    )


def _numbers(user, **params):
    filters = no_order.Filters(params).filters()
    return {row["number"].text for row in no_order.rows(user, filters, date(2026, 12, 22))}


def _reference(client, intervention) -> str:
    page = client.get(reverse("interventions:detail", args=[intervention.number])).content.decode()
    start = page.index("<dt>Référence du bon</dt>")
    return page[start : page.index("</dd>", start)]


def test_neither_a_visit_nor_an_order_by_email_waits_for_a_work_order(bureau):
    waiting = factories.intervention(bureau)
    visit = factories.intervention(bureau, kind=Kind.ENTRETIEN, due_date=date(2027, 1, 10))
    ordered = factories.intervention(bureau)
    _by_email(ordered)
    # Un e-mail encore à traiter n'a pas d'intervention : il ne vide pas le tableau.
    factories.received_order(problem="no_attachment")
    for params in ({}, {"etat": "toutes", "clients": "tous"}):
        assert _numbers(bureau, **params) == {waiting.number}
    assert _numbers(bureau, q=visit.number) == _numbers(bureau, q=ordered.number) == set()


def test_an_order_whose_file_was_removed_still_waits(bureau):
    """Le bon joint puis « Retiré » n'est plus là : la régie doit le renvoyer."""
    job = factories.intervention(bureau)
    factories.received_order(status="demande", intervention=job)
    assert _numbers(bureau) == {job.number}


def test_the_sheet_says_there_is_no_order_to_wait_for(office, bureau):
    visit = factories.intervention(bureau, kind=Kind.ENTRETIEN, due_date=date(2027, 1, 10))
    assert "<dd>Entretien : pas de bon" in _reference(office, visit)
    ordered = factories.intervention(bureau)
    order = _by_email(ordered)
    reference = _reference(office, ordered)
    # Le jour de l'e-mail, heure suisse, et l'e-mail lui-même à portée de main.
    assert "Commandée par e-mail le 22.12.2026" in reference
    assert f'href="{reverse("intake:detail", args=[order.pk])}"' in reference
    plain = _reference(office, factories.intervention(bureau))
    assert "Pas encore reçue" in plain and "e-mail" not in plain


def test_a_written_reference_stays_and_the_email_is_still_named(office, bureau):
    ordered = factories.intervention(bureau, work_order_ref="B-2026-77")
    _by_email(ordered, received_at=SENT)
    reference = _reference(office, ordered)
    assert "<dd>B-2026-77" in reference and "commandée par e-mail le 22.12.2026" in reference


def test_the_worker_reads_nothing_of_the_email(login_client, bureau, technicien):
    job = factories.planned(bureau, [technicien], date(2026, 12, 22))
    order = _by_email(job)
    page = login_client(technicien).get(reverse("field:detail", args=[job.number]))
    assert page.status_code == 200
    text = page.content.decode()
    assert "e-mail" not in text and reverse("intake:detail", args=[order.pk]) not in text
