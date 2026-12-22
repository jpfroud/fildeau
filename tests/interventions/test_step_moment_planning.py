"""Moment d'une étape de chantier au planning (spec 024, R2 à R5, FR-005, FR-008).

Une seule règle pour le créneau d'un rendez-vous et le moment d'une étape (``slot_errors``) ;
la partie du jour qu'un moment couvre suit les horaires de l'entreprise, reçus en valeurs
(``StepMoment``) ; les horaires de la période se lisent une fois (``opening``). Données
fictives ; aucune date du jour : un lundi fixe, des heures fixes.
"""

import re
from datetime import UTC, date, datetime, time, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.core.models import SiteSettings, WorkingDay
from apps.interventions import agenda, closures, planning
from apps.interventions.absences import planning_alerts
from apps.interventions.appointments import (
    Appointment,
    AppointmentSlot,
    StepMoment,
    slot_errors,
)
from apps.interventions.availability import DayHours
from apps.worksites import services as worksite_services
from tests import factories
from tests.worksites import make

MONDAY = date(2026, 12, 14)
SATURDAY = MONDAY + timedelta(days=5)
SUNDAY = MONDAY + timedelta(days=6)
MATIN, APRES_MIDI = AppointmentSlot.MATIN, AppointmentSlot.APRES_MIDI
JOURNEE, HEURE = AppointmentSlot.JOURNEE, AppointmentSlot.HEURE
# Journée de base fictive : 07:30–12:00 et 13:00–16:30.
MORNING = (7 * 60 + 30, 12 * 60)
AFTERNOON = (13 * 60, 16 * 60 + 30)
FULL = DayHours(MORNING, AFTERNOON)
PRECISE = StepMoment(HEURE, time(10), time(15, 30))


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    # 9 h à Zurich, un lundi.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


# Une seule validation (R2) -------------------------------------------------------------------


@pytest.mark.parametrize("slot", [MATIN, APRES_MIDI, JOURNEE])
def test_a_known_moment_without_hours_is_valid(slot):
    assert slot_errors(slot, None, None, noun="moment") == {}


def test_precise_hours_are_valid_when_the_end_follows_the_start():
    assert slot_errors(HEURE, time(10), time(15, 30), noun="moment") == {}


def test_an_unknown_moment_is_named_with_the_word_of_the_form():
    assert slot_errors("", None, None, noun="moment") == {"slot": "Choisissez un moment."}
    assert slot_errors("soir", None, None) == {"slot": "Choisissez un créneau."}


@pytest.mark.parametrize("times", [(None, None), (time(10), None), (None, time(15))])
def test_precise_hours_need_both_times(times):
    assert slot_errors(HEURE, *times, noun="moment") == {
        "start_time": "Indiquez l'heure de début et l'heure de fin."
    }


@pytest.mark.parametrize("end", [time(10), time(9, 59)])
def test_the_end_follows_the_start(end):
    assert slot_errors(HEURE, time(10), end, noun="moment") == {
        "end_time": "L'heure de fin doit suivre l'heure de début."
    }


def test_hours_are_refused_with_another_moment():
    assert slot_errors(MATIN, time(8), None, noun="moment") == {
        "start_time": (
            "Ces heures ne servent qu'avec « Heures précises » : "
            "effacez-les ou choisissez ce moment."
        )
    }


def test_the_messages_of_an_appointment_do_not_change():
    """Le créneau d'un rendez-vous garde mot pour mot ses messages (R2)."""
    cases = [
        (Appointment(MONDAY, MONDAY, ""), {"slot": ["Choisissez un créneau."]}),
        (
            Appointment(MONDAY, MONDAY, HEURE, time(10), None),
            {"start_time": ["Indiquez l'heure de début et l'heure de fin."]},
        ),
        (
            Appointment(MONDAY, MONDAY, HEURE, time(10), time(9)),
            {"end_time": ["L'heure de fin doit suivre l'heure de début."]},
        ),
        (
            Appointment(MONDAY, MONDAY, MATIN, time(10), None),
            {
                "start_time": [
                    "Ces heures ne servent qu'avec « Heures précises » : "
                    "effacez-les ou choisissez ce créneau."
                ]
            },
        ),
    ]
    for appointment, expected in cases:
        with pytest.raises(ValidationError) as raised:
            appointment.validate()
        assert raised.value.message_dict == expected


# Partie du jour couverte (R3) ----------------------------------------------------------------


def test_the_morning_ends_where_the_company_morning_ends():
    hours = DayHours((7 * 60 + 30, 12 * 60 + 30), (13 * 60 + 30, 17 * 60))
    assert StepMoment(MATIN).window(hours) == (0, 12 * 60 + 30)
    assert StepMoment(APRES_MIDI).window(hours) == (12 * 60 + 30, 24 * 60)


def test_without_a_morning_range_the_split_is_the_start_of_the_afternoon():
    hours = DayHours(None, AFTERNOON)
    assert StepMoment(MATIN).window(hours) == (0, 13 * 60)
    assert StepMoment(APRES_MIDI).window(hours) == (13 * 60, 24 * 60)


def test_without_company_hours_the_split_is_noon():
    assert StepMoment(MATIN).window(None) == (0, 12 * 60)
    assert StepMoment(APRES_MIDI).window(DayHours()) == (12 * 60, 24 * 60)


def test_a_whole_day_and_precise_hours_ignore_the_split():
    assert StepMoment(JOURNEE).window(FULL) == (0, 24 * 60)
    assert StepMoment().window(None) == (0, 24 * 60)
    assert PRECISE.window(FULL) == (10 * 60, 15 * 60 + 30)


# Jours occupés (R4) --------------------------------------------------------------------------


def test_a_morning_step_needs_a_company_morning_that_weekday():
    assert StepMoment(MATIN).occupies(FULL)
    assert not StepMoment(MATIN).occupies(DayHours(None, AFTERNOON))
    assert StepMoment(APRES_MIDI).occupies(DayHours(None, AFTERNOON))
    assert not StepMoment(APRES_MIDI).occupies(DayHours(MORNING, None))


def test_without_company_hours_every_moment_occupies_the_day():
    for moment in (StepMoment(MATIN), StepMoment(APRES_MIDI), StepMoment(), PRECISE):
        assert moment.occupies(None)


def test_a_whole_day_and_precise_hours_occupy_every_open_day():
    for hours in (DayHours(MORNING, None), DayHours(None, AFTERNOON), FULL):
        assert StepMoment().occupies(hours)
        assert PRECISE.occupies(hours)


# Mots du moment ------------------------------------------------------------------------------


def test_words_of_each_moment():
    assert [m.when for m in (StepMoment(MATIN), StepMoment(APRES_MIDI), PRECISE)] == [
        "Matin",
        "Après-midi",
        "10:00–15:30",
    ]
    assert [m.short for m in (StepMoment(MATIN), StepMoment(APRES_MIDI), PRECISE)] == [
        "matin",
        "après-midi",
        "10:00–15:30",
    ]
    assert [m.in_a_sentence for m in (StepMoment(MATIN), StepMoment(APRES_MIDI), PRECISE)] == [
        "le matin",
        "l'après-midi",
        "de 10:00 à 15:30",
    ]


def test_a_whole_day_says_nothing():
    whole = StepMoment()
    assert whole.all_day
    assert (whole.when, whole.short, whole.in_a_sentence) == ("", "", "")


def test_the_moment_is_copied_from_a_step():
    class Step:
        slot, start_time, end_time = HEURE, time(10), time(15, 30)

    assert StepMoment.of(Step()) == PRECISE


# Horaires de la période, lus une fois (R4, revue technique RV8) ------------------------------


def _set_hours():
    """Lundi à vendredi 07:30–12:00 et 13:00–16:30 ; samedi matin ; dimanche fermé."""
    for weekday in range(7):
        if weekday == 6:
            WorkingDay.objects.create(weekday=weekday)
        elif weekday == 5:
            WorkingDay.objects.create(weekday=weekday, morning_start=time(8), morning_end=time(12))
        else:
            WorkingDay.objects.create(
                weekday=weekday,
                morning_start=time(7, 30),
                morning_end=time(12),
                afternoon_start=time(13),
                afternoon_end=time(16, 30),
            )


@pytest.mark.django_db
def test_without_company_hours_the_week_is_open_monday_to_friday(django_assert_num_queries):
    with closures.use(), django_assert_num_queries(1):
        found = planning.opening(MONDAY, SUNDAY)
    assert found.days == frozenset(MONDAY + timedelta(days=n) for n in range(5))
    assert found.hours_of(MONDAY) is None


@pytest.mark.django_db
def test_the_opening_gives_the_days_and_the_hours_of_each_weekday(django_assert_num_queries):
    _set_hours()
    with closures.use(), django_assert_num_queries(1):
        found = planning.opening(MONDAY, SUNDAY)
    assert SATURDAY in found.days
    assert SUNDAY not in found.days
    assert found.hours_of(MONDAY) == FULL
    assert found.hours_of(SATURDAY) == DayHours((8 * 60, 12 * 60), None)
    assert planning.open_days(MONDAY, SUNDAY) == found.days


# Jours occupés selon le moment (FR-008, R4) -------------------------------------------------

THURSDAY_BEFORE = MONDAY - timedelta(days=4)
TUESDAY_AFTER = MONDAY + timedelta(days=8)
WEEK = [MONDAY + timedelta(days=n) for n in range(6)]  # lundi à samedi


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        (StepMoment(MATIN), WEEK),  # le samedi a un matin
        (StepMoment(APRES_MIDI), WEEK[:5]),  # le samedi n'a pas d'après-midi
        (StepMoment(), WEEK),
        (PRECISE, WEEK),
    ],
)
def test_the_days_a_moment_occupies_follow_the_company_hours(moment, expected):
    _set_hours()
    found = planning.opening(MONDAY, SUNDAY)
    assert found.site_days(MONDAY, SUNDAY, moment) == expected
    with closures.use(lambda start, end: closures.ClosedDays({WEEK[1]: "Fermeture"})):
        closed = planning.opening(MONDAY, SUNDAY)
    assert WEEK[1] not in closed.site_days(MONDAY, SUNDAY, moment)


@pytest.mark.django_db
@pytest.mark.parametrize("moment", [StepMoment(MATIN), StepMoment(APRES_MIDI), PRECISE])
def test_without_company_hours_a_moment_occupies_monday_to_friday(moment):
    found = planning.opening(MONDAY, SUNDAY)
    assert found.site_days(MONDAY, SUNDAY, moment) == WEEK[:5]


# Barres de la semaine à la demi-journée (FR-009, R5, revue technique RV1) ---------------------


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, name="Villa des Essais", team=[technicien])


def _step(site, actor, worker, slot, start, end=None, times=(None, None), label="Gros œuvre"):
    return worksite_services.add_step(
        site,
        actor=actor,
        label=label,
        start_date=start,
        end_date=end or start,
        team=[worker],
        slot=slot,
        start_time=times[0],
        end_time=times[1],
    )


def _bars(worker):
    week = planning.office_week(MONDAY, today=MONDAY, lane_px=planning.WEEK_LANE_PX)
    row = next(row for row in week.rows if row.worker == worker)
    return [(bar.start, bar.span, bar.before, bar.after) for bar in row.bars if bar.site]


@pytest.mark.django_db
def test_a_morning_step_is_a_half_bar_each_morning(site, bureau, technicien):
    _step(site, bureau, technicien, MATIN, MONDAY, MONDAY + timedelta(days=2))
    # Lundi, mardi et mercredi matin, une demi-journée chacun : jamais allongée dans l'après-midi
    # libre pour écrire son libellé (RV1).
    assert _bars(technicien) == [(1, 1, False, False), (3, 1, False, False), (5, 1, False, False)]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("slot", "times", "expected"),
    [
        (APRES_MIDI, (None, None), [(2, 1, False, False)]),
        (HEURE, (time(10), time(15, 30)), [(1, 2, False, False)]),  # passe la séparation
        (HEURE, (time(13, 30), time(15)), [(2, 1, False, False)]),
        (HEURE, (time(8), time(12)), [(1, 1, False, False)]),  # finit à la séparation
    ],
)
def test_a_partial_step_covers_the_halves_it_touches(
    site, bureau, technicien, slot, times, expected
):
    _set_hours()
    _step(site, bureau, technicien, slot, MONDAY, times=times)
    assert _bars(technicien) == expected


@pytest.mark.django_db
def test_the_arrows_stay_on_the_first_and_the_last_half_bar(site, bureau, technicien):
    _step(site, bureau, technicien, MATIN, THURSDAY_BEFORE, TUESDAY_AFTER)
    bars = _bars(technicien)
    assert [bar[:2] for bar in bars] == [(1, 1), (3, 1), (5, 1), (7, 1), (9, 1)]
    assert [bar[2:] for bar in bars] == [
        (True, False),
        (False, False),
        (False, False),
        (False, False),
        (False, True),
    ]


@pytest.mark.django_db
def test_a_whole_day_step_is_still_one_bar(site, bureau, technicien):
    _step(site, bureau, technicien, JOURNEE, MONDAY, MONDAY + timedelta(days=2))
    [(start, span, before, after)] = _bars(technicien)
    assert (start, before, after) == (1, False, False)
    assert span >= 6


@pytest.mark.django_db
def test_the_week_page_writes_the_moment_and_keeps_it_whole_in_the_tooltip(
    login_client, site, bureau, technicien
):
    _step(site, bureau, technicien, HEURE, MONDAY, times=(time(10), time(15, 30)))
    page = login_client(bureau).get(reverse("planning:week")).content.decode()
    assert re.search(r'<li class="bar ws-bar at-1 span-2">', page)
    assert f'title="Chantier Villa des Essais – Gros œuvre · 10:00–15:30 · {site.number} ·' in (
        page
    )
    assert '<span class="stp-when">10:00–15:30</span>' in page


# Jour, mois et avertissement de D-275 (FR-010, FR-011, FR-024, R6) ---------------------------

TUESDAY = MONDAY + timedelta(days=1)


def _track_absences():
    SiteSettings.objects.update_or_create(
        pk=1, defaults={"company_name": "", "absences_tracked": True}
    )


def _lines_of(view, name):
    [worker] = [worker for worker in view.workers if worker.marker.name == name]
    return [line.text for line in worker.lines]


@pytest.mark.django_db
def test_the_day_writes_the_moment_and_frees_the_afternoon(site, bureau, technicien):
    _set_hours()
    _track_absences()
    _step(site, bureau, technicien, MATIN, MONDAY)
    assert _lines_of(agenda.day(MONDAY), "Tom Terrain") == [
        "Sur chantier le matin : Villa des Essais – Gros œuvre",
        "Disponible 13:00–16:30",
    ]


@pytest.mark.django_db
def test_an_afternoon_step_leaves_a_morning_only_day_free(site, bureau, technicien):
    _set_hours()
    _track_absences()
    _step(site, bureau, technicien, APRES_MIDI, SATURDAY)
    assert _lines_of(agenda.day(SATURDAY), "Tom Terrain") == ["Disponible 08:00–12:00"]


@pytest.mark.django_db
def test_the_month_says_the_moment_beside_the_name(site, bureau, technicien):
    _step(site, bureau, technicien, MATIN, MONDAY, TUESDAY)
    _step(site, bureau, technicien, HEURE, TUESDAY, times=(time(14), time(16)), label="Dépose")
    month = agenda.month(date(2026, 12, 1), today=MONDAY)
    cells = {cell.day: cell for week in month.weeks for cell in week}
    assert "sur chantier : Tom Terrain (matin)" in cells[MONDAY].sentence
    assert "sur chantier : Tom Terrain (matin, 14:00–16:00)" in cells[TUESDAY].sentence


def _site_alerts(intervention):
    return [alert for alert in planning_alerts(intervention) if "sur le chantier" in alert]


@pytest.mark.django_db
def test_the_alert_follows_the_moment_of_the_step(site, bureau, technicien):
    _set_hours()
    _step(site, bureau, technicien, MATIN, MONDAY, MONDAY + timedelta(days=2), label="Colonnes")
    afternoon = factories.planned(bureau, [technicien], TUESDAY, "apres_midi")
    late = factories.planned(
        bureau, [technicien], TUESDAY, "heure", start_time=time(13), end_time=time(14)
    )
    assert _site_alerts(afternoon) == []
    assert _site_alerts(late) == []
    for slot, times in (
        ("matin", (None, None)),
        ("journee", (None, None)),
        ("heure", (time(11), time(13))),
    ):
        morning = factories.planned(
            bureau, [technicien], TUESDAY, slot, start_time=times[0], end_time=times[1]
        )
        assert _site_alerts(morning) == [
            f"Attention : Tom Terrain est sur le chantier {site.number} Villa des Essais "
            "(étape « Colonnes », le matin) le mardi 15.12.2026."
        ], slot


@pytest.mark.django_db
def test_a_whole_day_step_still_warns_for_any_appointment(site, bureau, technicien):
    _set_hours()
    _step(site, bureau, technicien, JOURNEE, TUESDAY, label="Colonnes")
    afternoon = factories.planned(bureau, [technicien], TUESDAY, "apres_midi")
    assert _site_alerts(afternoon) == [
        f"Attention : Tom Terrain est sur le chantier {site.number} Villa des Essais "
        "(étape « Colonnes ») le mardi 15.12.2026."
    ]
