"""Corrections du bureau : heures, matériel et compte rendu, journalisés (T145).

US5-4, FR-044, CA-6 (qui, quand, l'élément, avant et après), SC-007 ; règles du terrain
D-036 et D-037 ; D-047 ; D-048 (rien n'est écrasé en silence).
"""

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.interventions import corrections, fieldwork, services
from apps.interventions.models import Intervention, MaterialLine, Status, TimeEntry
from apps.interventions.planning import Appointment
from tests import factories

pytestmark = pytest.mark.django_db

ZURICH = ZoneInfo("Europe/Zurich")
CREATED_AT = datetime(2026, 12, 10, 9, tzinfo=ZURICH)
MONDAY = date(2026, 12, 14)
TUESDAY = date(2026, 12, 15)
TODAY = date(2026, 12, 16)


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    monkeypatch.setattr(fieldwork, "today", lambda: TODAY)


def _created_earlier(intervention):
    Intervention.objects.filter(pk=intervention.pk).update(created_at=CREATED_AT)
    intervention.refresh_from_db()
    return intervention


@pytest.fixture
def planned(bureau, technicien, technicien_b):
    """Intervention du lundi, à deux intervenants."""
    return _created_earlier(factories.planned(bureau, [technicien, technicien_b], MONDAY))


@pytest.fixture
def entry(planned, technicien):
    """Heures saisies sur le terrain : lundi de 8 h à 10 h."""
    fieldwork.record_hours(
        planned,
        actor=technicien,
        token=uuid.uuid4(),
        day=MONDAY,
        workers=[technicien],
        start_time=time(8),
        end_time=time(10),
    )
    planned.refresh_from_db()
    return TimeEntry.objects.get(intervention=planned)


@pytest.fixture
def line(planned, technicien):
    """Matériel noté sur le terrain : 2 pce · Joint."""
    fieldwork.add_material(
        planned, actor=technicien, token=uuid.uuid4(), quantity=2, unit="pce", label="Joint"
    )
    planned.refresh_from_db()
    return MaterialLine.objects.get(intervention=planned)


def _journal(intervention, action=None):
    entries = AuditEntry.objects.filter(object_type="intervention", object_id=str(intervention.pk))
    if action:
        entries = entries.filter(action=action)
    return list(entries.order_by("pk"))


def _version(intervention):
    return Intervention.objects.get(pk=intervention.pk).version


def _snapshot(intervention):
    """Tout ce qu'une correction refusée ne doit pas changer."""
    current = Intervention.objects.get(pk=intervention.pk)
    return (
        current.version,
        current.status,
        current.report,
        list(TimeEntry.objects.values_list("pk", "removed_at", "day", "start_time", "end_time")),
        list(MaterialLine.objects.values_list("pk", "removed_at", "quantity", "unit", "label")),
        AuditEntry.objects.count(),
    )


# Heures -------------------------------------------------------------------------------------


def test_office_adds_hours_for_an_assigned_worker(planned, bureau, technicien_b):
    version = _version(planned)
    added = corrections.add_hours(
        planned,
        actor=bureau,
        version=version,
        worker=technicien_b,
        day=MONDAY,
        duration_minutes=45,
    )
    assert (added.worker, added.entered_by, added.minutes) == (technicien_b, bureau, 45)
    [journal] = _journal(planned, "time_entry.add")
    assert (journal.actor, journal.field, journal.new_value) == (
        bureau,
        "Lou Lavabo",
        added.label,
    )
    planned.refresh_from_db()
    assert planned.version == version + 1
    # Le bureau corrige le dossier : il ne change pas le statut (D-047).
    assert planned.status == Status.PLANIFIEE


def test_correcting_hours_replaces_the_line_in_one_journal_entry(planned, entry, bureau):
    old_label, version, journal = entry.label, _version(planned), len(_journal(planned))
    new = corrections.correct_hours(
        planned,
        entry.pk,
        actor=bureau,
        version=version,
        day=MONDAY,
        start_time=time(8),
        end_time=time(10, 30),
    )
    entry.refresh_from_db()
    assert (entry.removed_by, entry.is_removed) == (bureau, True)
    assert (new.worker, new.entered_by, new.end_time) == (entry.worker, bureau, time(10, 30))
    assert len(_journal(planned)) == journal + 1
    [update] = _journal(planned, "time_entry.update")
    assert (update.actor, update.field, update.old_value, update.new_value) == (
        bureau,
        "Tom Terrain",
        old_label,
        new.label,
    )
    assert "10:30" in update.new_value and "10:00" in update.old_value
    assert _version(planned) == version + 1
    assert TimeEntry.objects.filter(intervention=planned).count() == 2


def test_a_correction_may_overlap_the_line_it_replaces(planned, entry, bureau):
    corrections.correct_hours(
        planned,
        entry.pk,
        actor=bureau,
        version=_version(planned),
        day=MONDAY,
        start_time=time(9),
        end_time=time(11),
    )
    assert TimeEntry.objects.get(removed_at__isnull=True).start_time == time(9)


def test_a_duration_replaces_start_and_end(planned, entry, bureau):
    new = corrections.correct_hours(
        planned, entry.pk, actor=bureau, version=_version(planned), day=TUESDAY, duration_minutes=90
    )
    assert (new.day, new.start_time, new.duration_minutes) == (TUESDAY, None, 90)


def test_same_hours_change_nothing(planned, entry, bureau):
    before = _snapshot(planned)
    result = corrections.correct_hours(
        planned,
        entry.pk,
        actor=bureau,
        version=_version(planned),
        day=MONDAY,
        start_time=time(8),
        end_time=time(10),
    )
    assert result is None
    assert _snapshot(planned) == before


@pytest.fixture
def busy_elsewhere(bureau, technicien):
    """Le même technicien, ailleurs le lundi : de 10 h à 12 h, puis 20 h en durée (24 h en tout)."""
    other = _created_earlier(factories.planned(bureau, [technicien], MONDAY, "apres_midi"))
    for values in ({"start_time": time(10), "end_time": time(12)}, {"duration_minutes": 20 * 60}):
        fieldwork.record_hours(
            other,
            actor=technicien,
            token=uuid.uuid4(),
            day=MONDAY,
            workers=[technicien],
            **values,
        )
    return other


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"day": date(2026, 12, 17), "duration_minutes": 60}, "pas encore passé"),
        (
            {"day": date(2026, 12, 9), "duration_minutes": 60},
            "avant la réception de l'intervention",
        ),
        ({"day": MONDAY, "start_time": time(10), "end_time": time(9)}, "La fin doit suivre"),
        ({"day": MONDAY, "start_time": time(8)}, "le début et la fin"),
        ({"day": MONDAY}, "le début et la fin"),
        ({"day": MONDAY, "duration_minutes": 0}, "entre 1 minute et 24 heures"),
        ({"day": MONDAY, "start_time": time(9), "end_time": time(11)}, "a déjà des heures"),
        ({"day": MONDAY, "duration_minutes": 121}, "plus de 24 heures"),
    ],
)
def test_corrections_follow_the_field_rules(
    planned, entry, bureau, busy_elsewhere, values, message
):
    before = _snapshot(planned)
    with pytest.raises(ValidationError, match=message):
        corrections.correct_hours(
            planned, entry.pk, actor=bureau, version=_version(planned), **values
        )
    assert _snapshot(planned) == before


def test_removing_hours_keeps_the_line(planned, entry, bureau):
    version = _version(planned)
    corrections.remove_hours(planned, entry.pk, actor=bureau, version=version)
    entry.refresh_from_db()
    assert (entry.is_removed, entry.removed_by) == (True, bureau)
    [journal] = _journal(planned, "time_entry.remove")
    assert (journal.actor, journal.field, journal.old_value) == (bureau, "Tom Terrain", entry.label)
    assert _version(planned) == version + 1
    assert TimeEntry.objects.filter(pk=entry.pk).exists()


def test_hours_of_a_deactivated_worker_are_corrected(planned, entry, bureau, technicien):
    technicien.is_active = False
    technicien.save()
    corrections.correct_hours(
        planned, entry.pk, actor=bureau, version=_version(planned), day=MONDAY, duration_minutes=60
    )
    corrections.add_hours(
        planned,
        actor=bureau,
        version=_version(planned),
        worker=technicien,
        day=TUESDAY,
        duration_minutes=30,
    )
    assert TimeEntry.objects.filter(worker=technicien, removed_at__isnull=True).count() == 2


def test_a_worker_removed_from_the_intervention_keeps_his_hours_editable(
    planned, entry, bureau, technicien, technicien_b
):
    services.plan_intervention(
        planned,
        appointment=Appointment.of(planned),
        workers=[technicien_b],
        version=_version(planned),
        actor=bureau,
    )
    assert technicien in corrections.eligible_workers(planned)
    corrections.add_hours(
        planned,
        actor=bureau,
        version=_version(planned),
        worker=technicien,
        day=TUESDAY,
        duration_minutes=30,
    )


def test_hours_only_for_workers_of_the_intervention(planned, bureau, make_user):
    stranger = make_user("autre.tech", role="technicien")
    assert stranger not in corrections.eligible_workers(planned)
    before = _snapshot(planned)
    with pytest.raises(ValidationError, match="n'est pas un intervenant"):
        corrections.add_hours(
            planned,
            actor=bureau,
            version=_version(planned),
            worker=stranger,
            day=MONDAY,
            duration_minutes=30,
        )
    assert _snapshot(planned) == before


def test_line_of_another_intervention_is_not_found(planned, entry, line, bureau, technicien):
    other = _created_earlier(factories.planned(bureau, [technicien], TUESDAY))
    version = _version(other)
    with pytest.raises(Http404):
        corrections.correct_hours(
            other, entry.pk, actor=bureau, version=version, day=MONDAY, duration_minutes=30
        )
    with pytest.raises(Http404):
        corrections.remove_hours(other, entry.pk, actor=bureau, version=version)
    with pytest.raises(Http404):
        corrections.remove_material(other, line.pk, actor=bureau, version=version)
    assert not entry.is_removed and not TimeEntry.objects.filter(removed_at__isnull=False)


def test_a_line_corrected_meanwhile_is_signalled(planned, entry, bureau, direction):
    corrections.correct_hours(
        planned,
        entry.pk,
        actor=direction,
        version=_version(planned),
        day=MONDAY,
        duration_minutes=60,
    )
    before = _snapshot(planned)
    with pytest.raises(corrections.LineGoneError, match="entre-temps"):
        corrections.correct_hours(
            planned,
            entry.pk,
            actor=bureau,
            version=_version(planned),
            day=MONDAY,
            duration_minutes=90,
        )
    with pytest.raises(corrections.LineGoneError):
        corrections.remove_hours(planned, entry.pk, actor=bureau, version=_version(planned))
    assert _snapshot(planned) == before


def test_stale_version_refuses_any_correction(planned, entry, line, bureau, direction):
    seen = _version(planned)
    corrections.add_material(
        planned, actor=direction, version=seen, quantity=1, unit="m", label="Tuyau"
    )
    before = _snapshot(planned)
    attempts = [
        lambda: corrections.correct_hours(
            planned, entry.pk, actor=bureau, version=seen, day=MONDAY, duration_minutes=60
        ),
        lambda: corrections.remove_hours(planned, entry.pk, actor=bureau, version=seen),
        lambda: corrections.add_hours(
            planned, actor=bureau, version=seen, worker=entry.worker, day=MONDAY, duration_minutes=5
        ),
        lambda: corrections.correct_material(
            planned, line.pk, actor=bureau, version=seen, quantity=3, unit="pce", label="Joint"
        ),
        lambda: corrections.remove_material(planned, line.pk, actor=bureau, version=seen),
        lambda: corrections.add_material(
            planned, actor=bureau, version=seen, quantity=1, unit="pce", label="Vanne"
        ),
        lambda: corrections.save_report(planned, actor=bureau, version=seen, text="Texte"),
    ]
    for attempt in attempts:
        with pytest.raises(services.StaleVersionError):
            attempt()
    assert _snapshot(planned) == before


@pytest.mark.parametrize(
    "status", ["en_cours", "a_poursuivre", "terminee", "facturee", "non_facturable", "annulee"]
)
def test_corrections_at_any_status(planned, entry, bureau, status):
    factories.force_status(planned, status)
    planned.refresh_from_db()
    reference = planned.invoice_ref
    corrections.correct_hours(
        planned, entry.pk, actor=bureau, version=planned.version, day=MONDAY, duration_minutes=60
    )
    planned.refresh_from_db()
    assert (planned.status, planned.invoice_ref) == (status, reference)


def test_accounts_outside_the_office_are_refused_by_the_service(planned, entry, line, technicien):
    version = _version(planned)
    before = _snapshot(planned)
    attempts = [
        lambda: corrections.correct_hours(
            planned, entry.pk, actor=technicien, version=version, day=MONDAY, duration_minutes=60
        ),
        lambda: corrections.remove_hours(planned, entry.pk, actor=technicien, version=version),
        lambda: corrections.remove_material(planned, line.pk, actor=technicien, version=version),
        lambda: corrections.save_report(planned, actor=technicien, version=version, text="x"),
    ]
    for attempt in attempts:
        with pytest.raises(PermissionDenied):
            attempt()
    assert _snapshot(planned) == before


# Matériel -----------------------------------------------------------------------------------


def test_office_adds_corrects_and_removes_material(planned, line, bureau):
    version = _version(planned)
    new = corrections.correct_material(
        planned, line.pk, actor=bureau, version=version, quantity="3", unit="pce", label="Joint"
    )
    line.refresh_from_db()
    assert (line.is_removed, line.removed_by) == (True, bureau)
    assert (new.quantity, new.added_by) == (Decimal("3"), bureau)
    [update] = _journal(planned, "material.update")
    assert (update.actor, update.field, update.old_value, update.new_value) == (
        bureau,
        "Joint",
        "2 pce · Joint",
        "3 pce · Joint",
    )
    added = corrections.add_material(
        planned,
        actor=bureau,
        version=_version(planned),
        quantity=Decimal("1.5"),
        unit="m",
        label="Tuyau",
    )
    assert str(added) == "1,5 m · Tuyau"
    corrections.remove_material(planned, added.pk, actor=bureau, version=_version(planned))
    [removal] = _journal(planned, "material.remove")
    assert (removal.field, removal.old_value) == ("Tuyau", "1,5 m · Tuyau")
    assert _version(planned) == version + 3


@pytest.mark.parametrize(
    ("quantity", "unit", "label"),
    [("0", "pce", "Joint"), ("-1", "pce", "Joint"), ("1.234", "pce", "Joint"), ("1", "", "Joint")],
)
def test_material_follows_the_field_rules(planned, line, bureau, quantity, unit, label):
    before = _snapshot(planned)
    with pytest.raises(ValidationError):
        corrections.correct_material(
            planned,
            line.pk,
            actor=bureau,
            version=_version(planned),
            quantity=quantity,
            unit=unit,
            label=label,
        )
    assert _snapshot(planned) == before


# Compte rendu -------------------------------------------------------------------------------


def test_office_corrects_the_report(planned, bureau, technicien):
    fieldwork.save_report(
        planned,
        actor=technicien,
        token=uuid.uuid4(),
        text="Joint changé.",
        base=fieldwork.fingerprint(""),
    )
    version = _version(planned)
    assert corrections.save_report(
        planned, actor=bureau, version=version, text="Joint changé sous l'évier.\r\n"
    )
    planned.refresh_from_db()
    assert planned.report == "Joint changé sous l'évier."
    assert (planned.report_updated_by, planned.version) == (bureau, version + 1)
    update = _journal(planned, "intervention.update")[-1]
    assert (update.actor, update.field, update.old_value, update.new_value) == (
        bureau,
        "report",
        "Joint changé.",
        "Joint changé sous l'évier.",
    )
    assert not corrections.save_report(
        planned, actor=bureau, version=planned.version, text="Joint changé sous l'évier."
    )
    with pytest.raises(ValidationError, match="10000"):
        corrections.save_report(planned, actor=bureau, version=planned.version, text="x" * 10_001)


def test_report_written_on_site_meanwhile_is_not_overwritten(planned, bureau, technicien):
    seen = _version(planned)
    fieldwork.save_report(
        planned,
        actor=technicien,
        token=uuid.uuid4(),
        text="Écrit sur place.",
        base=fieldwork.fingerprint(""),
    )
    with pytest.raises(services.StaleVersionError):
        corrections.save_report(planned, actor=bureau, version=seen, text="Écrit au bureau.")
    planned.refresh_from_db()
    assert planned.report == "Écrit sur place."


# Rappel pour une intervention facturée ------------------------------------------------------


def test_invoiced_intervention_is_corrected_with_a_bexio_reminder(
    login_client, planned, entry, bureau
):
    factories.force_status(planned, "facturee")
    planned.refresh_from_db()
    response = login_client(bureau).post(
        reverse("interventions:hours_correct", args=[planned.number, entry.pk]),
        {
            "version": planned.version,
            "day": "2026-12-14",
            "duration_h": "1",
            "duration_min": "30",
        },
        follow=True,
    )
    page = response.content.decode()
    assert "bexio" in page
    assert TimeEntry.objects.get(removed_at__isnull=True).minutes == 90
