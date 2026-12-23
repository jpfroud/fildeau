"""Journée de chacun (spéc. 023, US2) : lecture du jour, lignes sans motif, fragment, droits.

Comptes et données fictifs (factories).
"""

import re
from datetime import date, time

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.core.models import SiteSettings, WorkingDay
from apps.interventions import agenda, meetings, planning
from apps.interventions.absences import add_absence
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-12-21", date(2026, 12, 21)),
        ("2026-02-30", None),  # jour impossible
        ("21.12.2026", None),  # autre écriture
        ("1999-12-21", None),  # hors des années du planning
        ("", None),
        (None, None),
        (["2026-12-21"], None),
    ],
)
def test_parse_day_keeps_only_a_valid_day(value, expected):
    assert agenda.parse_day(value) == expected


def test_day_from_still_falls_back_to_today():
    assert agenda.day_from("faux", today=date(2026, 12, 22)) == date(2026, 12, 22)
    assert agenda.day_from("2026-12-21", today=date(2026, 12, 22)) == date(2026, 12, 21)


# La journée de chacun : les lignes de la vue du jour, sans motif (T017, D-462) ---------------

DAY = date(2026, 12, 14)  # un lundi
URL = "/interventions/intervenants-du-jour/"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(planning, "today", lambda: date(2026, 12, 13))


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _hours():
    """Lundi à vendredi 07:30–12:00 et 13:00–17:00, absences suivies."""
    WorkingDay.objects.bulk_create(
        WorkingDay(weekday=weekday)
        if weekday in (5, 6)
        else WorkingDay(
            weekday=weekday,
            morning_start=time(7, 30),
            morning_end=time(12),
            afternoon_start=time(13),
            afternoon_end=time(17),
        )
        for weekday in range(7)
    )
    SiteSettings.objects.update_or_create(
        pk=1, defaults={"company_name": "", "absences_tracked": True}
    )


def _busy_day(bureau, technicien, technicien_b):
    _hours()
    factories.planned(bureau, [technicien], DAY, "heure", start_time=time(8), end_time=time(10))
    add_absence(
        worker=technicien_b,
        start_date=DAY,
        end_date=DAY,
        period="matin",
        reason="formation",
        actor=bureau,
    )


def _texts(lines) -> list[str]:
    return [line.text for line in lines]


def test_worker_lines_are_the_day_view_without_the_reason(bureau, technicien, technicien_b):
    _busy_day(bureau, technicien, technicien_b)
    lines = agenda.worker_lines(DAY)
    assert _texts(lines[technicien_b.pk]) == ["Absent le matin", "Disponible 13:00–17:00"]
    assert _texts(lines[technicien.pk]) == [
        "En intervention 08:00–10:00",
        "Disponible 07:30–08:00, 10:00–12:00, 13:00–17:00",
    ]
    # La vue du jour ne dit plus le motif non plus (R28-8) : « Congé » ou « Absent ».
    view = {worker.marker.worker.pk: _texts(worker.lines) for worker in agenda.day(DAY).workers}
    assert view[technicien_b.pk][0] == "Absent le matin"
    assert view[technicien.pk] == _texts(lines[technicien.pk])


def test_the_list_says_each_moment_once_in_short_words(bureau, technicien, technicien_b):
    """Liste plus courte (D-468) : « le matin », jamais « heure non précisée » ; les rendez-vous du
    jour sur une ligne, chaque moment une fois. La vue du jour (planning) ne change pas."""
    _hours()
    for _ in range(2):
        factories.planned(bureau, [technicien], DAY, "matin")
    factories.planned(bureau, [technicien_b], DAY, "journee")
    factories.planned(bureau, [technicien_b], DAY, "heure", start_time=time(8), end_time=time(10))
    lines = agenda.worker_lines(DAY)
    assert _texts(lines[technicien.pk])[0] == "En intervention le matin"
    assert _texts(lines[technicien_b.pk])[0] == "En intervention toute la journée, 08:00–10:00"
    assert not any(
        "heure non précisée" in text for found in lines.values() for text in _texts(found)
    )
    view = {worker.marker.worker.pk: _texts(worker.lines) for worker in agenda.day(DAY).workers}
    assert view[technicien.pk][:2] == ["En intervention matin · heure non précisée"] * 2


def test_a_simple_meeting_keeps_its_words_in_the_short_lines(bureau, technicien):
    """FR-009 de la spécification 025 (relecture de f4) : dans « Planifier » et « Nouvelle
    intervention », une séance se lit « En rendez-vous », jamais « En intervention »."""
    _hours()
    factories.planned(bureau, [technicien], DAY, "matin")
    meetings.create_meeting(
        actor=bureau,
        people=[technicien],
        title="Séance fictive",
        kind="seance",
        start_date=DAY,
        end_date=None,
        slot="apres_midi",
        start_time=None,
        end_time=None,
        place="",
        note="",
    )
    texts = _texts(agenda.worker_lines(DAY)[technicien.pk])
    assert texts[:2] == ["En intervention le matin", "En rendez-vous l'après-midi"]


def test_without_hours_nobody_is_said_available(bureau, technicien):
    factories.planned(bureau, [technicien], DAY)
    lines = agenda.worker_lines(DAY)
    assert not any("Disponible" in text for text in _texts(lines[technicien.pk]))


# Fragment (T017, T019, revue T4) ---------------------------------------------------------------


def test_the_fragment_shows_each_day_and_keeps_the_checked(
    office, bureau, technicien, technicien_b
):
    _busy_day(bureau, technicien, technicien_b)
    response = office.get(URL, {"start_date": "2026-12-14", "workers": [technicien.pk]})
    assert response.status_code == 200
    page = response.content.decode()
    assert "Sous chaque nom, sa journée du lundi 14.12.2026." in page
    assert "Absent le matin" in page and "(formation)" not in page
    assert "En intervention 08:00–10:00" in page
    checked = re.findall(r'<input type="checkbox"[^>]*\bchecked>', page)
    assert len(checked) == 1 and f'value="{technicien.pk}"' in checked[0]
    assert 'aria-describedby="id_workers_0_day"' in page


@pytest.mark.parametrize("value", ["faux", "2026-02-30", ""])
def test_a_wrong_day_shows_the_names_only(office, bureau, technicien, technicien_b, value):
    _busy_day(bureau, technicien, technicien_b)
    page = office.get(URL, {"start_date": value}).content.decode()
    assert "Lavabo" in page and "Terrain" in page
    assert "Choisissez le premier jour pour voir la journée de chacun." in page
    assert "Absent" not in page and "En intervention" not in page


def test_an_unknown_intervention_is_not_found(office):
    assert office.get(URL, {"intervention": "2026-9999"}).status_code == 404


def test_a_deactivated_worker_already_assigned_stays_listed(office, bureau, technicien):
    job = factories.planned(bureau, [technicien], DAY)
    technicien.is_active = False
    technicien.save(update_fields=["is_active"])
    page = office.get(URL, {"intervention": job.number}).content.decode()
    assert "Terrain" in page
    # Sans l'intervention, un compte désactivé n'est pas proposé.
    assert "Terrain" not in office.get(URL).content.decode()


def test_the_fragment_reads_each_source_once(office, bureau, make_user):
    """Autant de lectures pour 2 intervenants occupés que pour 7 : rien n'est lu par personne
    ni par rendez-vous (revue technique, T4)."""
    _hours()

    def busy(first, count):
        for index in range(first, first + count):
            worker = make_user(f"terrain.{index}", role="technicien", last_name=f"Essai {index}")
            factories.planned(bureau, [worker], DAY)

    def reads():
        # Premier affichage : session lue, et chacun reçoit sa couleur une fois pour toutes
        # (colors.colors_for) ; le second est celui de tous les jours.
        office.get(URL, {"start_date": "2026-12-14"})
        with CaptureQueriesContext(connection) as queries:
            office.get(URL, {"start_date": "2026-12-14"})
        return len(queries.captured_queries)

    busy(0, 2)
    few = reads()
    busy(2, 5)
    assert reads() == few
