"""Chaque écriture d'heures demande la garde des semaines validées (lot F6, T018, FR-014,
D-266, research.md R3).

Le planning ne connaît pas l'app des heures : il appelle ``timekeeping.check_open`` dans la
transaction de l'écriture, avant d'écrire. Sans fournisseur, rien ne change ; avec un refus,
rien n'est écrit.
"""

import uuid
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError

from apps.core.models import AuditEntry
from apps.interventions import corrections, fieldwork, timekeeping
from apps.interventions.models import Intervention, TimeEntry
from tests import factories

pytestmark = pytest.mark.django_db

ZURICH = ZoneInfo("Europe/Zurich")
MONDAY = date(2026, 12, 14)
TUESDAY = date(2026, 12, 15)
TODAY = date(2026, 12, 16)
REFUSED = "Semaine validée (essai) : rien n'est enregistré."


class Recorder:
    """Faux fournisseur : note chaque appel de la garde et chaque annonce ; refuse s'il le doit."""

    def __init__(self, refuse=False):
        self.calls = []
        self.changes = []
        self.refuse = refuse

    def check_open(self, worker_ids, days, *, actor=None):
        self.calls.append((list(worker_ids), list(days), actor.pk if actor else None))
        if self.refuse:
            raise ValidationError(REFUSED)

    def changed(self, worker_id, days, what, *, actor):
        self.changes.append((worker_id, days, what, actor.pk))

    def home(self, user, now):
        return timekeeping.HomeHours(timekeeping.ZERO)


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    monkeypatch.setattr(fieldwork, "today", lambda: TODAY)


@pytest.fixture
def job(bureau, technicien, technicien_b):
    found = factories.planned(bureau, [technicien, technicien_b], MONDAY)
    Intervention.objects.filter(pk=found.pk).update(
        created_at=datetime(2026, 12, 10, 9, tzinfo=ZURICH)
    )
    found.refresh_from_db()
    return found


def _version(job) -> int:
    return Intervention.objects.get(pk=job.pk).version


def _entry(job, worker, day=MONDAY, hour=8):
    return TimeEntry.objects.create(
        intervention=job,
        worker=worker,
        day=day,
        start_time=time(hour),
        end_time=time(hour + 1),
        entered_by=worker,
    )


def _writes(job, bureau, technicien, technicien_b):
    """Les cinq écritures d'heures, chacune avec les personnes et les jours qu'elle touche."""
    mine = _entry(job, technicien)
    office = _entry(job, technicien_b, TUESDAY)
    gone = _entry(job, technicien_b, TUESDAY, hour=10)
    return [
        (
            lambda: fieldwork.record_hours(
                job,
                actor=technicien,
                token=uuid.uuid4(),
                day=TUESDAY,
                workers=[technicien, technicien_b],
                start_time=time(14),
                end_time=time(15),
            ),
            (sorted([technicien.pk, technicien_b.pk]), [TUESDAY], technicien.pk),
        ),
        (
            lambda: fieldwork.remove_time_entry(job, mine.pk, actor=technicien),
            ([technicien.pk], [MONDAY], technicien.pk),
        ),
        (
            lambda: corrections.add_hours(
                job,
                actor=bureau,
                version=_version(job),
                worker=technicien,
                day=MONDAY,
                start_time=time(10),
                end_time=time(11),
            ),
            ([technicien.pk], [MONDAY], bureau.pk),
        ),
        (
            lambda: corrections.correct_hours(
                job,
                office.pk,
                actor=bureau,
                version=_version(job),
                day=MONDAY,
                start_time=time(12),
                end_time=time(13),
            ),
            ([technicien_b.pk], [MONDAY, TUESDAY], bureau.pk),
        ),
        (
            lambda: corrections.remove_hours(job, gone.pk, actor=bureau, version=_version(job)),
            ([technicien_b.pk], [TUESDAY], bureau.pk),
        ),
    ]


def test_a_refusal_writes_nothing(job, bureau, technicien, technicien_b):
    writes = _writes(job, bureau, technicien, technicien_b)
    lines = list(TimeEntry.objects.values_list("pk", "removed_at"))
    journal = AuditEntry.objects.count()
    refusing = Recorder(refuse=True)
    with timekeeping.use(refusing):
        for write, _expected in writes:
            with pytest.raises(ValidationError) as refused:
                write()
            assert refused.value.messages == [REFUSED]
    assert refusing.calls == [expected for _write, expected in writes]
    assert refusing.changes == []
    assert list(TimeEntry.objects.values_list("pk", "removed_at")) == lines
    assert AuditEntry.objects.count() == journal


def test_without_a_provider_every_write_goes_through(job, bureau, technicien, technicien_b):
    writes = _writes(job, bureau, technicien, technicien_b)
    with timekeeping.use():
        for write, _expected in writes:
            write()
    kept = TimeEntry.objects.filter(removed_at__isnull=True)
    # Deux saisies du terrain et l'ajout du bureau ; la correction remplacée puis retirée.
    assert sorted((line.worker_id, line.day, line.start_time) for line in kept) == sorted(
        [
            (technicien.pk, TUESDAY, time(14)),
            (technicien_b.pk, TUESDAY, time(14)),
            (technicien.pk, MONDAY, time(10)),
            (technicien_b.pk, MONDAY, time(12)),
        ]
    )


def test_an_accepting_provider_sees_each_write_once(job, bureau, technicien, technicien_b):
    writes = _writes(job, bureau, technicien, technicien_b)
    accepting = Recorder()
    with timekeeping.use(accepting):
        for write, _expected in writes:
            write()
    assert accepting.calls == [expected for _write, expected in writes]
    # La personne est prévenue de ce que le bureau change, jamais de ses propres saisies (D-543) ;
    # pour des heures déplacées, l'ancien jour puis le nouveau.
    assert accepting.changes == [
        (technicien.pk, [MONDAY], timekeeping.ADDED, bureau.pk),
        (technicien_b.pk, [TUESDAY, MONDAY], timekeeping.CORRECTED, bureau.pk),
        (technicien_b.pk, [TUESDAY], timekeeping.REMOVED, bureau.pk),
    ]
