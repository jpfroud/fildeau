"""Pause de midi comprise dans une plage d'heures (recette R10-6, D-640).

Horaires de l'entreprise du lundi au vendredi : 07:30–12:00 et 13:00–17:00 ; le samedi fermé.
"""

import html
import uuid
from datetime import date, time

import pytest
from django.urls import reverse

from apps.core.models import WorkingDay
from apps.interventions import breaks, corrections, fieldwork
from apps.interventions.models import TimeEntry
from tests import factories

pytestmark = pytest.mark.django_db
MONDAY = date(2026, 12, 14)
SATURDAY = date(2026, 12, 19)
# Plages qui touchent la pause sans la dépasser des deux côtés (relecture de R10-6).
EDGES = [(time(12), time(13)), (time(12), time(14)), (time(11), time(13))]


@pytest.fixture(autouse=True)
def company_hours():
    for weekday in range(5):
        WorkingDay.objects.update_or_create(
            weekday=weekday,
            defaults={
                "morning_start": time(7, 30),
                "morning_end": time(12),
                "afternoon_start": time(13),
                "afternoon_end": time(17),
            },
        )


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    monkeypatch.setattr(fieldwork, "today", lambda: date(2026, 12, 21))


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def job(bureau, technicien):
    return factories.planned(bureau, [technicien], MONDAY)


def _lines(job):
    return [
        (entry.start_time, entry.end_time)
        for entry in TimeEntry.objects.filter(intervention=job, removed_at__isnull=True).order_by(
            "start_time"
        )
    ]


def test_pieces_cut_around_the_whole_break():
    assert breaks.pieces(MONDAY, time(11), time(14), True) == [
        (time(11), time(12)),
        (time(13), time(14)),
    ]
    assert breaks.pieces(MONDAY, time(11), time(14), False) == [(time(11), time(14))]
    # Dépassée des deux côtés seulement (relecture) ; un jour fermé n'a pas de pause.
    for start, end in EDGES:
        assert breaks.within(MONDAY, start, end) is None
        assert breaks.pieces(MONDAY, start, end, True) == [(start, end)]
    assert breaks.pieces(MONDAY, time(12, 30), time(14), True) == [(time(12, 30), time(14))]
    assert breaks.pieces(SATURDAY, time(11), time(14), True) == [(time(11), time(14))]
    assert breaks.pieces(MONDAY, None, None, True) == [(None, None)]


@pytest.mark.parametrize(("start", "end"), EDGES)
def test_a_range_that_touches_the_break_keeps_all_its_hours(job, bureau, technicien, start, end):
    """Relecture de R10-6 : 12:00–13:00 pile (urgence à midi), commencé à 12:00 ou fini à 13:00 :
    rien n'est retiré, même la case cochée ; une seule ligne, chez l'ouvrier comme au bureau."""
    fieldwork.record_hours(
        job,
        actor=technicien,
        token=uuid.uuid4(),
        day=MONDAY,
        workers=[technicien],
        start_time=start,
        end_time=end,
        remove_break=True,
    )
    assert _lines(job) == [(start, end)]
    job.refresh_from_db()
    entry = corrections.add_hours(
        job,
        actor=bureau,
        version=job.version,
        worker=technicien,
        day=date(2026, 12, 15),
        start_time=start,
        end_time=end,
        remove_break=True,
    )
    assert (entry.start_time, entry.end_time) == (start, end)
    job.refresh_from_db()
    # Correction aux mêmes heures, case cochée : rien ne change.
    unchanged = corrections.correct_hours(
        job,
        entry.pk,
        actor=bureau,
        version=job.version,
        day=date(2026, 12, 15),
        start_time=start,
        end_time=end,
        remove_break=True,
    )
    assert unchanged is None
    assert TimeEntry.objects.filter(intervention=job, removed_at__isnull=True).count() == 2


@pytest.mark.parametrize(
    ("remove", "expected"),
    [
        (True, [(time(11), time(12)), (time(13), time(14))]),
        (False, [(time(11), time(14))]),
    ],
)
def test_the_field_hours_lose_the_break_only_when_asked(job, technicien, remove, expected):
    fieldwork.record_hours(
        job,
        actor=technicien,
        token=uuid.uuid4(),
        day=MONDAY,
        workers=[technicien],
        start_time=time(11),
        end_time=time(14),
        remove_break=remove,
    )
    assert _lines(job) == expected


def test_the_office_adds_and_corrects_without_the_break(job, bureau, technicien):
    entry = corrections.add_hours(
        job,
        actor=bureau,
        version=job.version,
        worker=technicien,
        day=MONDAY,
        start_time=time(11),
        end_time=time(14),
    )
    assert _lines(job) == [(time(11), time(14))]
    job.refresh_from_db()
    # Mêmes heures, pause retirée : la ligne se coupe en deux (pas « rien ne change »).
    corrections.correct_hours(
        job,
        entry.pk,
        actor=bureau,
        version=job.version,
        day=MONDAY,
        start_time=time(11),
        end_time=time(14),
        remove_break=True,
    )
    assert _lines(job) == [(time(11), time(12)), (time(13), time(14))]
    job.refresh_from_db()
    corrections.add_hours(
        job,
        actor=bureau,
        version=job.version,
        worker=technicien,
        day=date(2026, 12, 15),
        start_time=time(8),
        end_time=time(16),
        remove_break=True,
    )
    assert TimeEntry.objects.filter(intervention=job, day=date(2026, 12, 15)).count() == 2


def test_the_pages_carry_the_breaks_for_the_script(job, login_client, technicien, office):
    expected = '"0": ["12:00", "13:00", "1 h"]'
    field = login_client(technicien).get(reverse("field:hours", args=[job.number]))
    page = html.unescape(field.content.decode())
    assert expected in page and 'name="remove_break"' in page
    assert "data-hours-box" in page
    desk = html.unescape(office.get(f"/interventions/{job.number}/heures/").content.decode())
    assert expected in desk and 'name="remove_break"' in desk
