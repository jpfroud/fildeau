"""Demande créée par la tâche de nuit (constat R08-4, D-779) : « Créée automatiquement le … pour
l'échéance du … », jamais le nom d'un collègue, ni sur la fiche ni dans le journal."""

from datetime import date

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.maintenance import generate
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def job(rule):
    [job] = generate.run(date(2027, 8, 1)).created
    return job


def _received(client, intervention) -> str:
    page = client.get(reverse("interventions:detail", args=[intervention.number])).content.decode()
    start = page.index('<p class="detail-received">')
    return page[start : page.index("</p>", start)]


def test_the_sheet_says_that_nobody_noted_it(login_client, bureau, job):
    line = _received(login_client(bureau), job)
    day = f"{timezone.localdate(job.created_at):%d.%m.%Y}"
    assert f"Créée automatiquement le {day} pour l'échéance du 31.08.2027" in line
    assert "Reçue" not in line and bureau.display_name not in line


def test_a_request_noted_by_hand_keeps_who_and_when(login_client, bureau):
    line = _received(login_client(bureau), factories.intervention(bureau))
    assert "Reçue le" in line and f"par {bureau.display_name}" in line


def test_the_journal_says_the_system(login_client, bureau, direction, job):
    url = reverse("interventions:journal", args=[job.number])
    page = login_client(direction).get(url).content.decode()
    assert "Demande créée" in page and page.count("Système") >= 2
    assert bureau.display_name not in page
    # La base garde au nom de qui l'entretien tourne : son auteur.
    assert job.created_by == bureau
