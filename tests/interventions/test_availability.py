"""Disponibilité honnête, fonctions pures (T022 ; US4, FR-017 à FR-019, SC-004, R1, R2).

Aucune base de données : les horaires, absences et interventions d'un jour sont donnés tels
quels. Consigne de JP : jamais « Disponible » par simple absence de rendez-vous.
"""

from datetime import time

import pytest

from apps.interventions.appointments import StepMoment
from apps.interventions.availability import (
    ABSENT,
    AVAILABLE,
    CLOSED,
    FULL,
    INTERVENTION,
    NO_FREE_RANGE,
    NOT_WORKING,
    NOT_WORKING_KIND,
    NOTHING,
    DayAbsence,
    DayHours,
    DaySite,
    DayWork,
    clash,
    free_ranges,
    lines_for,
)


def m(text: str) -> int:
    hours, minutes = text.split(":")
    return int(hours) * 60 + int(minutes)


MONDAY = DayHours((m("07:30"), m("12:00")), (m("13:00"), m("17:00")))
CLOSED_DAY = DayHours()


def work(start, end, number="2026-0001"):
    return DayWork(number, "heure", m(start), m(end))


def slot_work(slot, number="2026-0002"):
    bounds = {"matin": (0, 720), "apres_midi": (720, 1440), "journee": (0, 1440)}[slot]
    return DayWork(number, slot, *bounds)


def texts(lines):
    return [(line.kind, line.text) for line in lines]


def state(*, absences=(), works=(), hours=MONDAY, tracked=True, note=""):
    return texts(
        lines_for(
            absences=list(absences), works=list(works), hours=hours, tracked=tracked, note=note
        )
    )


# Cas 1 à 7 de US4 ----------------------------------------------------------------------------


def test_case_1_without_hours_never_available():
    assert state(hours=None) == [(NOTHING, "Disponibilité inconnue")]
    assert state(hours=None, works=[work("08:00", "10:00")]) == [
        (INTERVENTION, "En intervention 08:00–10:00")
    ]


def test_case_2_absences_not_confirmed_never_available():
    assert state(tracked=False) == [(NOTHING, "Disponibilité inconnue")]
    assert state(tracked=False, works=[work("08:00", "10:00")]) == [
        (INTERVENTION, "En intervention 08:00–10:00")
    ]


def test_case_3_free_ranges_around_an_intervention():
    assert state(works=[work("08:00", "10:00")]) == [
        (INTERVENTION, "En intervention 08:00–10:00"),
        (AVAILABLE, "Disponible 07:30–08:00, 10:00–12:00, 13:00–17:00"),
    ]


@pytest.mark.parametrize(
    "slot, free",
    [
        ("matin", "Disponible 13:00–17:00"),
        ("apres_midi", "Disponible 07:30–12:00"),
    ],
)
def test_case_4_a_half_day_without_hours_leaves_the_other_half(slot, free):
    """Recette R24-1 (D-630) : une intervention « Matin » sans heure prend tout le matin et laisse
    l'après-midi libre, et inversement ; jamais « Disponible » dans son moment."""
    found = state(works=[slot_work(slot)])
    assert found[0][1].endswith("· heure non précisée")
    assert found[1] == (AVAILABLE, free)


def test_case_4_a_whole_day_without_hours_leaves_nothing():
    found = state(works=[slot_work("journee")])
    assert found[0][1].endswith("· heure non précisée")
    assert all(kind != AVAILABLE for kind, _ in found)
    assert found[-1] == (FULL, NO_FREE_RANGE)


def test_case_4_precise_hours_in_the_free_half_still_count():
    assert state(works=[slot_work("apres_midi"), work("08:00", "09:00")])[-1] == (
        AVAILABLE,
        "Disponible 07:30–08:00, 09:00–12:00",
    )


def test_case_5_closed_day():
    assert state(hours=CLOSED_DAY) == [(CLOSED, "Hors horaires")]
    assert state(hours=CLOSED_DAY, works=[work("09:00", "10:00")]) == [
        (INTERVENTION, "En intervention 09:00–10:00")
    ]


def test_case_6_morning_absence_leaves_the_afternoon():
    assert state(absences=[DayAbsence("matin", "congé")]) == [
        (ABSENT, "Absent le matin (congé)"),
        (AVAILABLE, "Disponible 13:00–17:00"),
    ]


def test_whole_day_absence_shows_only_the_absence():
    assert state(absences=[DayAbsence("journee", "formation")]) == [(ABSENT, "Absent (formation)")]


def test_afternoon_absence_on_a_morning_only_day_keeps_the_morning():
    morning_only = DayHours((m("08:00"), m("12:00")), None)
    assert state(hours=morning_only, absences=[DayAbsence("apres_midi", "autre")]) == [
        (ABSENT, "Absent l'après-midi (autre)"),
        (AVAILABLE, "Disponible 08:00–12:00"),
    ]


def test_morning_absence_on_a_morning_only_day_leaves_nothing():
    morning_only = DayHours((m("08:00"), m("12:00")), None)
    assert state(hours=morning_only, absences=[DayAbsence("matin", "congé")]) == [
        (ABSENT, "Absent le matin (congé)")
    ]


def test_fully_booked_day():
    found = state(works=[work("07:30", "12:00"), work("13:00", "17:00", "2026-0003")])
    assert found[-1] == (FULL, "Aucune plage libre")


def test_absent_morning_and_busy_afternoon():
    found = state(absences=[DayAbsence("matin", "congé")], works=[work("13:00", "17:00")])
    assert found == [
        (ABSENT, "Absent le matin (congé)"),
        (INTERVENTION, "En intervention 13:00–17:00"),
        (FULL, "Aucune plage libre"),
    ]


def test_lines_are_absences_then_interventions_in_order():
    found = lines_for(
        absences=[DayAbsence("apres_midi", "congé")],
        works=[work("10:00", "11:00", "2026-0009"), work("08:00", "09:00", "2026-0004")],
        hours=MONDAY,
        tracked=True,
    )
    assert [line.kind for line in found] == [ABSENT, INTERVENTION, INTERVENTION, AVAILABLE]
    assert [line.number for line in found[1:3]] == ["2026-0004", "2026-0009"]


# Règle prudente des demi-journées (R1) --------------------------------------------------------


def test_morning_absence_removes_the_whole_morning_range_even_past_noon():
    late_morning = DayHours((m("07:00"), m("12:15")), (m("13:00"), m("17:00")))
    found = state(hours=late_morning, absences=[DayAbsence("matin", "congé")])
    assert found[-1] == (AVAILABLE, "Disponible 13:00–17:00")
    assert "12:00–12:15" not in found[-1][1]


def test_afternoon_absence_removes_the_whole_afternoon_range_even_before_noon():
    early_afternoon = DayHours((m("07:00"), m("11:30")), (m("11:45"), m("16:00")))
    found = state(hours=early_afternoon, absences=[DayAbsence("apres_midi", "congé")])
    assert found[-1] == (AVAILABLE, "Disponible 07:00–11:30")
    assert "11:45" not in found[-1][1]


def test_continuous_day_with_a_morning_absence():
    continuous = DayHours((m("07:00"), m("12:00")), (m("12:00"), m("16:00")))
    assert state(hours=continuous, absences=[DayAbsence("matin", "congé")])[-1] == (
        AVAILABLE,
        "Disponible 12:00–16:00",
    )


# Plages ----------------------------------------------------------------------------------------


def test_touching_free_ranges_are_merged():
    continuous = DayHours((m("07:00"), m("12:00")), (m("12:00"), m("16:00")))
    assert free_ranges(continuous, [], []) == [(m("07:00"), m("16:00"))]


def test_interventions_outside_the_hours_do_not_matter():
    assert free_ranges(MONDAY, [], [work("18:00", "19:00")]) == MONDAY.ranges()


def test_hours_from_a_working_day_row():
    class Row:
        morning_start, morning_end = time(7, 30), time(12)
        afternoon_start = afternoon_end = None

    hours = DayHours.of(Row())
    assert hours == DayHours((450, 720), None)
    assert not hours.closed and DayHours().closed


# Intervenant désactivé ou retiré du terrain (R2) ---------------------------------------------


@pytest.mark.parametrize("note", ["compte désactivé", "n'intervient plus sur le terrain"])
def test_a_worker_with_a_note_only_has_their_lines(note):
    assert state(note=note) == []
    assert state(note=note, works=[work("08:00", "10:00")]) == [
        (INTERVENTION, "En intervention 08:00–10:00")
    ]
    for hours in (None, CLOSED_DAY, MONDAY):
        for tracked in (False, True):
            kinds = {kind for kind, _ in state(note=note, hours=hours, tracked=tracked)}
            assert not kinds & {AVAILABLE, FULL, NOTHING, CLOSED}


# Plages limitées aux demi-journées travaillées (lot F6, D-268 ; revue technique, R3) --------
# Même table pour le planning du jour et pour les heures (tests/timesheets/test_rules.py).

MORNING_ONLY = DayHours((m("07:30"), m("12:00")), None)
AFTERNOON_ONLY = DayHours(None, (m("13:00"), m("16:30")))
TWO_RANGES = DayHours((m("07:30"), m("12:00")), (m("13:00"), m("16:30")))

LIMITED = [
    # (horaires, matin, après-midi, plages attendues)
    (TWO_RANGES, True, True, [(450, 720), (780, 990)]),
    (TWO_RANGES, True, False, [(450, 720)]),
    (TWO_RANGES, False, True, [(780, 990)]),
    (TWO_RANGES, False, False, []),
    (MORNING_ONLY, True, True, [(450, 720)]),
    (MORNING_ONLY, True, False, [(450, 720)]),
    (MORNING_ONLY, False, True, []),
    (AFTERNOON_ONLY, True, True, [(780, 990)]),
    (AFTERNOON_ONLY, True, False, []),
    (AFTERNOON_ONLY, False, True, [(780, 990)]),
    (CLOSED_DAY, True, True, []),
    (CLOSED_DAY, False, False, []),
]


@pytest.mark.parametrize(("hours", "morning", "afternoon", "expected"), LIMITED)
def test_limited_keeps_only_the_worked_half_days(hours, morning, afternoon, expected):
    limited = hours.limited(morning, afternoon)
    assert limited.ranges() == expected
    assert limited.closed == (expected == [])


def test_limited_with_every_half_day_changes_nothing():
    for hours in (TWO_RANGES, MORNING_ONLY, AFTERNOON_ONLY, CLOSED_DAY):
        assert hours.limited(True, True) == hours


# Jours de travail des temps partiels (lot F6, US6, D-268) ------------------------------------


def _off(**extra):
    defaults = {"absences": [], "works": [], "hours": CLOSED_DAY, "tracked": True, "off": True}
    return texts(lines_for(**{**defaults, **extra}))


def test_a_day_off_says_not_working_never_available():
    assert _off() == [(NOT_WORKING_KIND, NOT_WORKING)]
    assert NOT_WORKING == "Ne travaille pas"


def test_not_working_stays_before_an_intervention_and_leaves_room_to_an_absence():
    # Recette R28-21 (D-831) : un travail posé un jour non travaillé se voit.
    assert _off(works=[work("20:00", "22:00")]) == [
        (NOT_WORKING_KIND, NOT_WORKING),
        (INTERVENTION, "En intervention 20:00–22:00"),
    ]
    assert _off(absences=[DayAbsence("journee", "congé")]) == [(ABSENT, "Absent (congé)")]


def test_a_holiday_or_a_closure_is_shown_before_not_working():
    assert _off(closed_label="Noël") == [(CLOSED, "Fermé · Noël")]


def test_available_only_in_the_worked_half_days():
    morning = MONDAY.limited(True, False)
    assert state(hours=morning) == [(AVAILABLE, "Disponible 07:30–12:00")]
    assert state(hours=MONDAY.limited(False, True)) == [(AVAILABLE, "Disponible 13:00–17:00")]


# N-G2 : deux rendez-vous d'une personne à la même heure ----------------------------------------


def moment(slot, *, meeting=""):
    start, end = {"matin": (0, m("12:00")), "apres_midi": (m("12:00"), m("24:00"))}.get(
        slot, (0, m("24:00"))
    )
    return DayWork("", slot, start, end, meeting)


def test_hours_that_cross_clash_hours_that_follow_do_not():
    assert clash(work("08:00", "10:00"), work("09:30", "11:00"))
    assert not clash(work("08:00", "10:00"), work("10:00", "11:00"))


def test_a_whole_moment_clashes_with_anything_in_it():
    """Une intervention de la journée ou un rendez-vous simple sans heure prend tout son moment
    (R6 de 025) : tout ce qui y tombe est pris en même temps."""
    assert clash(moment("journee"), moment("matin"))
    assert clash(moment("journee"), work("14:00", "15:00"))
    assert clash(moment("matin", meeting="Séance"), moment("matin"))
    assert clash(moment("matin", meeting="Séance"), work("09:00", "10:00"))
    assert not clash(moment("matin", meeting="Séance"), work("13:00", "14:00"))


def test_morning_interventions_without_hours_do_not_clash():
    """Deux interventions du matin sans heure, ou l'une d'elles et une heure du matin : elles se
    font l'une après l'autre, rien n'est en rouge."""
    assert not clash(moment("matin"), moment("matin"))
    assert not clash(moment("matin"), work("09:00", "10:00"))
    assert not clash(moment("apres_midi"), moment("matin"))


# Étape de chantier à un moment du jour (spec 024, FR-011, SC-002, R6) -----------------------

SITE_TITLE = "Villa des Essais – Gros œuvre"


def site(slot="journee", start=None, end=None):
    """Étape du jour, sa fenêtre lue avec les horaires de l'entreprise du lundi."""
    moment = StepMoment(
        slot, time.fromisoformat(start) if start else None, time.fromisoformat(end) if end else None
    )
    return DaySite.of(SITE_TITLE, "CH-2026-001", "/chantiers/CH-2026-001/", moment, MONDAY)


def line_texts(lines) -> list[str]:
    return [line.text for line in lines]


def test_a_morning_step_leaves_the_afternoon_available():
    lines = lines_for(absences=[], works=[], hours=MONDAY, tracked=True, sites=[site("matin")])
    assert line_texts(lines) == [f"Sur chantier le matin : {SITE_TITLE}", "Disponible 13:00–17:00"]
    assert (lines[0].kind, lines[0].number) == ("ws-site", "CH-2026-001")


def test_an_afternoon_step_leaves_the_morning_available():
    lines = lines_for(absences=[], works=[], hours=MONDAY, tracked=True, sites=[site("apres_midi")])
    assert line_texts(lines) == [
        f"Sur chantier l'après-midi : {SITE_TITLE}",
        "Disponible 07:30–12:00",
    ]


def test_precise_hours_leave_the_time_around_them():
    lines = lines_for(
        absences=[], works=[], hours=MONDAY, tracked=True, sites=[site("heure", "10:00", "15:30")]
    )
    assert line_texts(lines) == [
        f"Sur chantier 10:00–15:30 : {SITE_TITLE}",
        "Disponible 07:30–10:00, 15:30–17:00",
    ]


def test_a_whole_day_step_comes_first_like_on_the_field_home():
    """Revue GStack (passe 3, cas limites) : « Toute la journée » en tête, comme l'accueil du
    terrain et la carte du jour, puis l'étape du matin."""
    lines = lines_for(
        absences=[], works=[], hours=MONDAY, tracked=True, sites=[site("matin"), site("journee")]
    )
    assert line_texts(lines) == [
        f"Sur chantier : {SITE_TITLE}",
        f"Sur chantier le matin : {SITE_TITLE}",
    ]


def test_steps_and_interventions_follow_the_order_of_the_day():
    lines = lines_for(
        absences=[],
        works=[work("08:00", "10:00")],
        hours=MONDAY,
        tracked=True,
        sites=[site("apres_midi")],
    )
    assert line_texts(lines) == [
        "En intervention 08:00–10:00",
        f"Sur chantier l'après-midi : {SITE_TITLE}",
        "Disponible 07:30–08:00, 10:00–12:00",
    ]


@pytest.mark.parametrize(
    ("hours", "tracked", "works"),
    [
        (None, True, []),  # horaires de l'entreprise pas saisis
        (MONDAY, False, []),  # absences pas confirmées
        (MONDAY, True, [DayWork("2026-0002", "journee", m("00:00"), m("24:00"))]),
    ],
)
def test_a_morning_step_is_available_only_where_it_would_be_without_it(hours, tracked, works):
    """SC-002 : « Disponible » l'après-midi dans tous les cas où la personne le serait sans
    l'étape, jamais ailleurs (sans horaires, absences non confirmées, journée sans heure)."""
    without = lines_for(absences=[], works=works, hours=hours, tracked=tracked)
    with_step = lines_for(
        absences=[], works=works, hours=hours, tracked=tracked, sites=[site("matin")]
    )
    assert not any(line.kind == AVAILABLE for line in without)
    assert not any(line.kind == AVAILABLE for line in with_step)
    assert f"Sur chantier le matin : {SITE_TITLE}" in line_texts(with_step)


def test_a_morning_step_and_an_afternoon_job_without_hours_leave_nothing():
    """Recette R24-1 (D-630) : l'intervention de l'après-midi sans heure prend l'après-midi,
    l'étape le matin : plus de plage libre."""
    works = [DayWork("2026-0002", "apres_midi", m("12:00"), m("24:00"))]
    without = lines_for(absences=[], works=works, hours=MONDAY, tracked=True)
    assert line_texts(without)[-1] == "Disponible 07:30–12:00"
    with_step = lines_for(
        absences=[], works=works, hours=MONDAY, tracked=True, sites=[site("matin")]
    )
    assert (with_step[-1].kind, with_step[-1].text) == (FULL, NO_FREE_RANGE)


def test_half_days_of_a_part_time_worker_still_count():
    afternoons = MONDAY.limited(morning=False, afternoon=True)
    mornings = MONDAY.limited(morning=True, afternoon=False)
    lines = lines_for(absences=[], works=[], hours=afternoons, tracked=True, sites=[site("matin")])
    assert line_texts(lines)[-1] == "Disponible 13:00–17:00"
    lines = lines_for(absences=[], works=[], hours=mornings, tracked=True, sites=[site("matin")])
    assert line_texts(lines) == [f"Sur chantier le matin : {SITE_TITLE}", NO_FREE_RANGE]


def test_a_whole_day_step_is_never_available():
    lines = lines_for(absences=[], works=[], hours=MONDAY, tracked=True, sites=[site()])
    assert line_texts(lines) == [f"Sur chantier : {SITE_TITLE}"]
    assert free_ranges(MONDAY, [], [], [site()]) == []
    assert free_ranges(MONDAY, [], [], [site("matin")]) == [(m("13:00"), m("17:00"))]
