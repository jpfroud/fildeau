"""Heures facturables et dépassement (lot F6, spec 015, US3, FR-019, FR-020, research.md R5).

Les heures facturables sont la durée comptée si elle est fixée, sinon les heures saisies
gardées ; le dépassement vaut les heures saisies moins la durée comptée, s'il est positif. Ils
se lisent sur la fiche du bureau et dans « À facturer », jamais au terrain, sans notification.
"""

import html
import re
from datetime import date

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions.counted import billable
from apps.interventions.models import Intervention, Status, TimeEntry
from apps.notifications.models import Notification
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


def _entry(intervention, worker, minutes, **extra):
    return TimeEntry.objects.create(
        intervention=intervention,
        worker=worker,
        day=MONDAY,
        duration_minutes=minutes,
        entered_by=worker,
        **extra,
    )


@pytest.fixture
def done(bureau, technicien, technicien_b):
    """Intervention terminée : 1 h 45 et 1 h 30 saisies, 30 min retirées, 2 h 30 comptées."""
    intervention = factories.planned(bureau, [technicien, technicien_b], MONDAY)
    _entry(intervention, technicien, 105)
    _entry(intervention, technicien_b, 90)
    _entry(intervention, technicien_b, 30, removed_at=timezone.now(), removed_by=bureau)
    Intervention.objects.filter(pk=intervention.pk).update(
        status=Status.TERMINEE, counted_minutes=150
    )
    intervention.refresh_from_db()
    return intervention


def _page(response) -> str:
    assert response.status_code == 200
    return html.unescape(response.content.decode())


# Règle --------------------------------------------------------------------------------------


def test_billable_hours_are_the_counted_duration_and_the_overrun_is_the_excess(done):
    figures = billable(done.time_entries.all(), done.counted_minutes)
    assert (figures.entered, figures.counted, figures.billable, figures.overrun) == (
        195,
        150,
        150,
        45,
    )
    assert (figures.billable_text, figures.overrun_text) == ("2 h 30", "45 min")


def test_without_a_counted_duration_the_entered_hours_are_billed(done):
    figures = billable(done.time_entries.all(), None)
    assert (figures.billable, figures.overrun, figures.counted_text) == (195, 0, "")


def test_no_overrun_when_the_hours_stay_below_the_counted_duration(done):
    figures = billable(done.time_entries.all(), 240)
    assert (figures.billable, figures.overrun, figures.overrun_text) == (240, 0, "")


def test_no_hours_and_no_counted_duration_bill_nothing():
    figures = billable([], None)
    assert (figures.billable, figures.billable_text, figures.overrun) == (0, "", 0)


# Bureau -------------------------------------------------------------------------------------


def test_the_office_sheet_shows_billable_hours_and_the_overrun(login_client, bureau, done):
    page = _page(login_client(bureau).get(reverse("interventions:detail", args=[done.number])))
    assert re.search(r"<dt>Durée comptée</dt><dd>2 h 30</dd>", page)
    # Mots de la relecture du bureau (G17, D-443) : la règle de D-262 ne change pas.
    assert (
        '<dt>Durée à facturer</dt><dd>2 h 30<span class="ts-overrun">45 min de plus que prévu'
        "</span></dd>"
    ) in page
    assert "Dépassement" not in page and "Heures facturables" not in page
    # Au téléphone, le tableau des heures défile : sa zone se prend au clavier (axe-core).
    assert (
        '<div class="table-wrap" tabindex="0" role="region" '
        'aria-label="Heures saisies, défilement horizontal">'
    ) in page


def test_to_invoice_shows_the_duration_to_bill_and_what_overruns(
    login_client, bureau, technicien, done
):
    """Une colonne « Durée à facturer » à droite (G9, G17, D-443) : ce qui dépasse la durée
    comptée dessous, en orange ; « Aucune heure » en orange quand rien n'est à facturer."""
    other = factories.planned(bureau, [technicien], MONDAY)
    _entry(other, technicien, 60)
    empty = factories.planned(bureau, [technicien], MONDAY)
    Intervention.objects.filter(pk__in=[other.pk, empty.pk]).update(status=Status.TERMINEE)
    page = _page(login_client(bureau).get(reverse("billing:to_invoice")))
    assert '<th scope="col" class="num">Durée à facturer</th>' in page
    assert "Dépassement" not in page and "Heures facturables" not in page
    cell = 'class="num ts-labelled" data-label="Durée à facturer">'
    row = page.split(f">{done.number}</a>")[1].split("</tr>")[0]
    assert f'{cell}2 h 30<span class="hint ts-overrun">45 min de plus que prévu</span></td>' in row
    row = page.split(f">{other.number}</a>")[1].split("</tr>")[0]
    assert f"{cell}1 h</td>" in row
    row = page.split(f">{empty.number}</a>")[1].split("</tr>")[0]
    assert f'{cell}<span class="ts-overrun">Aucune heure</span></td>' in row


def test_finished_worksites_carry_no_billable_hours(login_client, bureau, done):
    site = make.worksite(bureau, name="Villa Terminée")
    make.finish(make.step(site, bureau, start=make.today()), bureau)
    page = _page(login_client(bureau).get(reverse("billing:to_invoice")))
    box = page.split('class="card ws-to-invoice"')[1].split("</section>")[0]
    assert "Villa Terminée" in box
    for figure in ("facturable", "Dépassement", "Durée comptée", "Durée à facturer", "que prévu"):
        assert figure not in box


def test_an_overrun_sends_no_notification(login_client, bureau, done):
    """Le dépassement s'indique au bureau, sans notification (FR-020) ; celles de la
    planification, envoyées avant, restent seules."""
    before = list(Notification.objects.values_list("pk", flat=True))
    office = login_client(bureau)
    office.get(reverse("interventions:detail", args=[done.number]))
    office.get(reverse("billing:to_invoice"))
    office.post(
        reverse("interventions:counted", args=[done.number]),
        {"version": done.version, "counted": "1 h"},
    )
    assert Intervention.objects.get(pk=done.pk).counted_minutes == 60
    assert list(Notification.objects.values_list("pk", flat=True)) == before
