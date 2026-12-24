"""Le bureau voit ce que le terrain a saisi et replanifie une intervention « En cours » (T133).

US4-10 (le bureau voit le résultat), FR-037, FR-038, D-033 (heures gardées après un retrait),
D-039, D-043.
"""

import re
import uuid
from datetime import time, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.interventions import fieldwork, photos, planning, services
from apps.interventions.models import ContinueAccess, ContinueReason, Status
from apps.interventions.planning import Appointment
from tests import factories, field_ends, files, pages

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def today():
    return timezone.localdate()


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def worked(bureau, technicien, technicien_b, today):
    """Intervention d'aujourd'hui où les deux techniciens ont saisi heures, matériel et photo."""
    intervention = factories.planned(bureau, [technicien, technicien_b], today)
    fieldwork.record_hours(
        intervention,
        actor=technicien,
        token=uuid.uuid4(),
        day=today,
        workers=[technicien, technicien_b],
        start_time=time(8),
        end_time=time(10, 30),
    )
    fieldwork.record_hours(
        intervention,
        actor=technicien_b,
        token=uuid.uuid4(),
        day=today,
        workers=[technicien_b],
        duration_minutes=45,
    )
    fieldwork.add_material(
        intervention, actor=technicien, token=uuid.uuid4(), quantity=2, unit="pce", label="Joint"
    )
    photo = photos.reduce(files.image("evier.jpg", "JPEG", (32, 24)))
    fieldwork.add_photos(intervention, [photo], actor=technicien_b, token=uuid.uuid4())
    intervention.refresh_from_db()
    fieldwork.save_report(
        intervention,
        actor=technicien,
        token=uuid.uuid4(),
        text="Joint remplacé sous l'évier.",
        base=fieldwork.fingerprint(""),
    )
    intervention.refresh_from_db()
    return intervention


def _detail(client, intervention):
    response = client.get(reverse("interventions:detail", args=[intervention.number]))
    return pages.as_read(response.content.decode())


def test_office_sees_hours_with_totals(office, worked):
    page = _detail(office, worked)
    assert "08:00–10:30" in page
    # Une durée ne se coupe pas à l'écran (liste t1, V1) : « 45 min » avec une espace insécable.
    assert "45\u00a0min" in page
    # 2 h 30 chacun le matin, puis 45 min pour Lou : 3 h 15 pour Lou, 5 h 45 en tout.
    assert re.search(r"Lou Lavabo\s*</t[hd]>\s*<td[^>]*>\s*3 h 15", page)
    assert re.search(r"Tom Terrain\s*</t[hd]>\s*<td[^>]*>\s*2 h 30", page)
    assert "5 h 45" in page


def test_office_sees_material_report_and_photo_author(office, worked):
    page = _detail(office, worked)
    assert "2 pce · Joint" in page
    assert "Joint remplacé sous l&#x27;évier." in page
    assert "modifié par Tom Terrain" in page
    assert "Photo · ajoutée par Lou Lavabo" in page


def test_removed_hours_are_not_counted(office, worked, technicien):
    entry = worked.time_entries.filter(worker=technicien).get()
    fieldwork.remove_time_entry(worked, entry.pk, actor=technicien)
    page = _detail(office, worked)
    assert "08:00–10:30" in page  # chez Lou
    assert "3 h 15" in page
    assert "Tom Terrain" in page


def test_office_sees_the_reason_to_continue(office, worked, technicien):
    field_ends.to_continue(
        worked,
        actor=technicien,
        token=uuid.uuid4(),
        kind=ContinueReason.PIECE_MANQUANTE,
        reason="Vanne à commander",
    )
    page = _detail(office, worked)
    assert "À poursuivre" in page
    assert "Pièce manquante : Vanne à commander" in page


def test_home_counts_what_is_to_reschedule_and_to_bill(office, bureau, technicien, worked, today):
    other = factories.planned(bureau, [technicien], today)
    field_ends.finish(worked, actor=technicien, token=uuid.uuid4())
    field_ends.to_continue(
        other,
        actor=technicien,
        token=uuid.uuid4(),
        kind=ContinueReason.ACCES_IMPOSSIBLE,
        access=ContinueAccess.OCCUPANT_ABSENT,
    )
    counts = planning.summary()
    assert (counts["a_reprogrammer"], counts["a_facturer"]) == (1, 1)
    page = office.get("/").content.decode()
    # « À reprogrammer » : nombre rouge du menu (lot F5, D-220) ; « À facturer » : sa tuile.
    assert '<span class="visually-hidden"> (1 à reprogrammer)</span>' in page
    assert re.search(r'<span class="count">1</span>\s*<span class="label">À facturer', page)


# Planifier « En cours » (D-043) -------------------------------------------------------------


def _replan(intervention, actor, appointment=None, workers=None):
    intervention.refresh_from_db()
    return services.plan_intervention(
        intervention,
        appointment=Appointment.of(intervention) if appointment is None else appointment,
        workers=list(
            workers if workers is not None else [a.worker for a in intervention.assignments.all()]
        ),
        version=intervention.version,
        actor=actor,
    )


def test_in_progress_can_be_moved_and_reinforced(bureau, technicien, technicien_b, today):
    intervention = factories.planned(bureau, [technicien], today)
    fieldwork.start(intervention, actor=technicien, token=uuid.uuid4())
    later = Appointment(today, today + timedelta(days=1), "journee")
    result = _replan(intervention, bureau, later, [technicien, technicien_b])
    assert result.changed
    intervention.refresh_from_db()
    assert intervention.status == Status.EN_COURS
    assert Appointment.of(intervention) == later
    assert intervention.assignments.count() == 2


@pytest.mark.parametrize("removed", ["date", "intervenants"])
def test_in_progress_keeps_a_day_and_a_worker(bureau, technicien, today, removed):
    intervention = factories.planned(bureau, [technicien], today)
    fieldwork.start(intervention, actor=technicien, token=uuid.uuid4())
    with pytest.raises(ValidationError, match="En cours"):
        if removed == "date":
            _replan(intervention, bureau, Appointment(), [technicien])
        else:
            _replan(intervention, bureau, workers=[])
    intervention.refresh_from_db()
    assert intervention.status == Status.EN_COURS
    assert intervention.assignments.count() == 1


def test_hours_stay_after_the_worker_is_removed(office, bureau, technicien, technicien_b, worked):
    _replan(worked, bureau, workers=[technicien])
    worked.refresh_from_db()
    assert worked.time_entries.filter(worker=technicien_b).count() == 2
    page = _detail(office, worked)
    assert "Lou Lavabo" in page and "3 h 15" in page
    technicien_b.is_active = False
    technicien_b.save()
    assert "3 h 15" in _detail(office, worked)


def test_plan_page_opens_for_in_progress(office, bureau, technicien, today):
    intervention = factories.planned(bureau, [technicien], today)
    fieldwork.start(intervention, actor=technicien, token=uuid.uuid4())
    response = office.get(reverse("interventions:plan", args=[intervention.number]))
    assert response.status_code == 200
    page = _detail(office, intervention)
    assert f'href="{reverse("interventions:plan", args=[intervention.number])}"' in page


def test_conflicts_are_reported_for_in_progress(bureau, technicien, today):
    first = factories.planned(bureau, [technicien], today, "journee")
    fieldwork.start(first, actor=technicien, token=uuid.uuid4())
    second = factories.planned(bureau, [technicien], today + timedelta(days=1), "matin")
    result = _replan(first, bureau, Appointment(today, today + timedelta(days=1), "journee"))
    assert [conflict.other for conflict in result.conflicts] == [second]
    first.refresh_from_db()
    assert first.status == Status.EN_COURS
