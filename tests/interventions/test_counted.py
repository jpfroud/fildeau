"""Durée comptée d'une intervention (lot F6, spec 015, US3, FR-018, D-262, research.md R5).

Le bureau la fixe, la change ou l'efface, déplacement compris (de 5 min à 99 h 55, par 5 min),
tant que l'intervention n'est pas facturée ; au journal. Le terrain n'y a jamais accès.
"""

import html
import time
from datetime import date

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.interventions import corrections
from apps.interventions.counted import COUNTED_INVALID, parse_counted
from apps.interventions.models import Intervention, Status
from apps.interventions.services import StaleVersionError
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def done(bureau, technicien):
    intervention = factories.planned(bureau, [technicien], date(2026, 12, 14))
    Intervention.objects.filter(pk=intervention.pk).update(status=Status.TERMINEE)
    intervention.refresh_from_db()
    return intervention


def _set(intervention, actor, minutes):
    intervention.refresh_from_db()
    return corrections.set_counted(
        intervention, actor=actor, version=intervention.version, minutes=minutes
    )


def _journal(intervention):
    return [
        (entry.actor.username, entry.field, entry.old_value, entry.new_value)
        for entry in AuditEntry.objects.filter(
            object_type="intervention",
            object_id=str(intervention.pk),
            action="intervention.counted",
        ).order_by("pk")
    ]


# Saisie -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("2 h 30", 150),
        ("2:30", 150),
        ("2h30", 150),
        ("2 h", 120),
        ("2.5", 150),
        ("2,5", 150),
        ("45 min", 45),
        ("0:05", 5),
        ("99 h 55", 5995),
        ("2 h 30 min", 150),
        ("2h30min", 150),
        ("2\th\t30", 150),
        ("2  h  30", 150),
        ("2\u00a0h\u00a030", 150),
        ("45\u00a0min", 45),
        ("", None),
        ("   ", None),
    ],
)
def test_the_counted_duration_is_read_like_the_hours(text, minutes):
    assert parse_counted(text) == minutes


@pytest.mark.parametrize("head", ["1h", "1 :", "1 h 5"])
def test_a_long_run_of_spaces_is_refused_at_once(head):
    """Ancienne lecture : retour arrière quadratique, plusieurs secondes pour 100 000 espaces
    (CodeQL py/polynomial-redos). Le formulaire borne déjà la saisie à 12 caractères."""
    started = time.perf_counter()
    with pytest.raises(ValidationError) as caught:
        parse_counted(head + " " * 100_000 + "x")
    # gstack-timing-ok: le délai est le critère lui-même (quelques millisecondes attendues,
    # environ 20 s par saisie avant la correction).
    assert time.perf_counter() - started < 1
    assert caught.value.messages == [COUNTED_INVALID]


@pytest.mark.parametrize(
    "text",
    ["2:07", "0", "0:00", "-1", "99:59", "100 h", "abc", "1e999999", "NaN", "Infinity"],
)
def test_a_wrong_counted_duration_is_refused(text):
    with pytest.raises(ValidationError) as caught:
        parse_counted(text)
    assert caught.value.messages == [COUNTED_INVALID]


# Service ------------------------------------------------------------------------------------


def test_the_office_sets_changes_and_clears_it_in_the_journal(done, bureau, direction):
    version = done.version
    assert _set(done, bureau, 150)
    done.refresh_from_db()
    assert (done.counted_minutes, done.version) == (150, version + 1)
    assert _set(done, direction, 60)
    assert _set(done, bureau, None)
    done.refresh_from_db()
    assert done.counted_minutes is None
    assert _journal(done) == [
        (bureau.username, "counted_minutes", "", "2 h 30"),
        (direction.username, "counted_minutes", "2 h 30", "1 h"),
        (bureau.username, "counted_minutes", "1 h", ""),
    ]


def test_the_same_value_changes_nothing(done, bureau):
    _set(done, bureau, 150)
    version = Intervention.objects.get(pk=done.pk).version
    assert not _set(done, bureau, 150)
    assert Intervention.objects.get(pk=done.pk).version == version
    assert len(_journal(done)) == 1


def test_a_technician_can_never_set_it(done, technicien):
    with pytest.raises(PermissionDenied):
        _set(done, technicien, 150)
    assert Intervention.objects.get(pk=done.pk).counted_minutes is None


def test_a_stale_screen_is_refused(done, bureau):
    with pytest.raises(StaleVersionError):
        corrections.set_counted(done, actor=bureau, version=done.version - 1, minutes=150)
    assert Intervention.objects.get(pk=done.pk).counted_minutes is None


def test_an_invoiced_intervention_keeps_its_counted_duration(done, bureau):
    _set(done, bureau, 150)
    Intervention.objects.filter(pk=done.pk).update(status=Status.FACTUREE, invoice_ref="FA-1")
    with pytest.raises(ValidationError, match="facturée"):
        _set(done, bureau, 60)
    assert Intervention.objects.get(pk=done.pk).counted_minutes == 150


# Écran du bureau ----------------------------------------------------------------------------


def _hours_url(intervention):
    return reverse("interventions:hours", args=[intervention.number])


def _counted_url(intervention):
    return reverse("interventions:counted", args=[intervention.number])


def test_the_office_sets_it_from_the_hours_page(login_client, bureau, done):
    office = login_client(bureau)
    page = html.unescape(office.get(_hours_url(done)).content.decode())
    assert "Durée comptée" in page
    assert f'action="{_counted_url(done)}"' in page
    typed = {"version": done.version, "counted_h": "2", "counted_min": "30"}
    response = office.post(_counted_url(done), typed)
    assert response.url == _hours_url(done)
    page = html.unescape(office.get(response.url).content.decode())
    assert "Durée comptée enregistrée : 2 h 30." in page
    assert 'name="counted_h" value="2"' in page and 'name="counted_min" value="30"' in page
    done.refresh_from_db()
    typed = {"version": done.version, "counted_h": "", "counted_min": ""}
    response = office.post(_counted_url(done), typed)
    page = html.unescape(office.get(response.url).content.decode())
    assert "Durée comptée effacée : les heures saisies sont facturées." in page
    assert Intervention.objects.get(pk=done.pk).counted_minutes is None


def test_a_wrong_value_or_a_stale_screen_keeps_the_input(login_client, bureau, done):
    office = login_client(bureau)
    typed = {"version": done.version, "counted_h": "2", "counted_min": "07"}
    response = office.post(_counted_url(done), typed)
    assert response.status_code == 200
    page = html.unescape(response.content.decode())
    assert COUNTED_INVALID in page
    assert 'name="counted_h" value="2"' in page and 'name="counted_min" value="07"' in page
    response = office.post(_counted_url(done), {"version": done.version - 1, "counted": "1 h"})
    page = html.unescape(response.content.decode())
    assert corrections.STALE_CORRECTION in page
    assert f'name="version" value="{done.version}"' in page
    assert Intervention.objects.get(pk=done.pk).counted_minutes is None


def test_an_invoiced_intervention_shows_no_form(login_client, bureau, done):
    Intervention.objects.filter(pk=done.pk).update(
        status=Status.FACTUREE, invoice_ref="FA-1", counted_minutes=150
    )
    office = login_client(bureau)
    page = html.unescape(office.get(_hours_url(done)).content.decode())
    assert "Durée comptée : 2 h 30. Cette intervention est facturée" in page
    assert f'action="{_counted_url(done)}"' not in page
    response = office.post(_counted_url(done), {"version": done.version, "counted": "1 h"})
    assert corrections.INVOICED_COUNTED in html.unescape(response.content.decode())


def test_a_technician_is_refused_the_counted_duration(login_client, technicien, done):
    field = login_client(technicien)
    assert (
        field.post(_counted_url(done), {"version": done.version, "counted": "1 h"}).status_code
        == 403
    )
    assert field.get(_hours_url(done)).status_code == 403
    assert Intervention.objects.get(pk=done.pk).counted_minutes is None
