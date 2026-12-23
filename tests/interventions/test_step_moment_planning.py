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
from apps.fleet import places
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
from tests import factories, pages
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


# Même minute (10:00:30) : rien de couvert dans la journée, refusé comme une fin égale (revue).
@pytest.mark.parametrize("end", [time(10), time(9, 59), time(10, 0, 30)])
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
    """Le moment d'un rendez-vous garde ses messages (R2), au nom de son champ près : « Moment »
    partout (R-22)."""
    cases = [
        (Appointment(MONDAY, MONDAY, ""), {"slot": ["Choisissez un moment."]}),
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
                    "effacez-les ou choisissez ce moment."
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
    # Vraie durée (``halves``) : la rallonge d'une demi-barre n'est pas du temps (décision 28).
    return [(bar.start, bar.halves, bar.before, bar.after) for bar in row.bars if bar.site]


@pytest.mark.django_db
def test_a_morning_step_is_a_half_bar_each_morning(site, bureau, technicien):
    _step(site, bureau, technicien, MATIN, MONDAY, MONDAY + timedelta(days=2))
    # Lundi, mardi et mercredi matin, une demi-journée chacun : son temps n'est jamais allongé
    # dans l'après-midi libre (RV1) ; le nom du chantier déborde sur cet après-midi, dans une
    # rallonge sans cadre ni fond (décision 28, D-633), comme pour un rendez-vous.
    assert _bars(technicien) == [(1, 1, False, False), (3, 1, False, False), (5, 1, False, False)]
    week = planning.office_week(MONDAY, today=MONDAY, lane_px=planning.WEEK_LANE_PX)
    row = next(row for row in week.rows if row.worker == technicien)
    # Lundi et mardi, la rallonge s'arrête au matin suivant ; mercredi, le nom peut déborder plus
    # loin sur les demi-journées libres (D-633).
    spans = [(bar.span, bar.fill) for bar in row.bars if bar.site]
    assert spans[:2] == [(2, 1)] * 2 and spans[2][0] >= 2 and spans[2][1] == 1


@pytest.mark.django_db
def test_a_step_of_several_halves_shows_each_person_once_a_day_with_its_moment(
    login_client, site, bureau, technicien
):
    """Réunion de 024 et de 025 : une étape du matin sur trois jours montre la personne une fois
    par jour, avec son moment, dans la semaine (une barre par jour, la semaine au téléphone jour
    par jour, R-135) et dans la page du jour."""
    _set_hours()
    _track_absences()
    _step(site, bureau, technicien, MATIN, MONDAY, MONDAY + timedelta(days=2))
    days = [MONDAY + timedelta(days=n) for n in range(3)]
    week = planning.office_week(MONDAY, today=MONDAY, lane_px=planning.WEEK_LANE_PX)
    row = next(row for row in week.rows if row.worker == technicien)
    assert [(bar.day, bar.halves) for bar in row.bars if bar.site] == [(day, 1) for day in days]
    by_day = {shown.day: shown for shown in week.by_day}
    for day in days:
        [step] = by_day[day].sites
        assert step.span.moment.when == "Matin"
        assert [marker.name for marker in step.people] == ["Tom Terrain"]
        assert _lines_of(agenda.day(day), "Tom Terrain") == [
            "Sur chantier le matin : Villa des Essais – Gros œuvre",
            "Disponible 13:00–16:30",
        ]
    page = pages.as_read(login_client(bureau).get(reverse("planning:week")).content.decode())
    # Semaine au téléphone : l'étape une fois par jour, son moment écrit avant son numéro.
    assert page.count(f'<span class="stp-when">Matin</span> · {site.number}') == 3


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
def test_whole_days_of_hours_make_one_bar_and_count_each_day_once(site, bureau, technicien):
    """Recette R23-11 (D-634) : des heures qui prennent le matin et l'après-midi, sur des jours qui
    se suivent, font une seule barre, comme une étape de toute la journée, au lieu d'une barre par
    jour où il ne restait que les heures. Un mercredi dont le matin va jusqu'à 16:00 n'en prend
    que le matin : sa barre coupe la suite en deux. La semaine au téléphone compte la personne
    une fois par jour."""
    _set_hours()
    WorkingDay.objects.filter(weekday=2).update(
        morning_end=time(16), afternoon_start=None, afternoon_end=None
    )
    friday = MONDAY + timedelta(days=4)
    _step(site, bureau, technicien, HEURE, MONDAY, friday, times=(time(10), time(15, 30)))
    assert _bars(technicien) == [(1, 4, False, False), (5, 1, False, False), (7, 4, False, False)]
    week = planning.office_week(MONDAY, today=MONDAY, lane_px=planning.WEEK_LANE_PX)
    row = next(row for row in week.rows if row.worker == technicien)
    days = [MONDAY + timedelta(days=n) for n in range(5)]
    assert [(bar.run, bar.day) for bar in row.bars if bar.site] == [
        (tuple(days[:2]), None),
        ((days[2],), days[2]),
        (tuple(days[3:]), None),
    ]
    assert [bar.days for bar in row.bars if bar.site] == [
        "du lundi 14.12 au mardi 15.12",
        "",
        "du jeudi 17.12 au vendredi 18.12",
    ]
    by_day = {shown.day: shown for shown in week.by_day}
    for day in days:
        [step] = by_day[day].sites
        assert [marker.name for marker in step.people] == ["Tom Terrain"]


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
    page = pages.as_read(login_client(bureau).get(reverse("planning:week")).content.decode())
    # Sa journée en plein, le libellé dans la rallonge (D-633) ; sous 1024 px, son jour entier.
    bar = r'<li class="bar ws-bar at-1 span-([3-9]|1[0-4]) dat-1 dsp-2 bar--extended fill-2">'
    assert re.search(bar, page)
    title = "Chantier Villa des Essais – Gros œuvre · Lundi 14.12 · 10:00–15:30"
    assert f'title="{title} · {site.number} ·' in page
    # Le chantier d'abord, ses heures ensuite, visibles sur l'ordinateur aussi (recette R23-11,
    # D-634) ; le jour dit au téléphone quelle barre est celle de quel jour (revue GStack, design).
    # Sur la tablette, le moment passe en deuxième ligne (R24-8).
    when = '<span class="bar-when"> · <span class="stp-when">10:00–15:30</span></span>'
    site_name = '<span class="bar-site">Villa des Essais – Gros œuvre</span>'
    assert f'<span class="bar-kind">Chantier </span>{site_name}{when}</span>' in page
    assert '<span class="bar-time" aria-hidden="true">10:00–15:30</span>' in page
    assert 'Lundi 14.12 · <span class="bar-num">' in page


@pytest.mark.django_db
def test_a_half_bar_says_its_half_by_its_place_and_keeps_precise_hours(
    login_client, site, bureau, technicien
):
    """Revue GStack (passe 3, design) : côte à côte, une demi-barre du matin ou de l'après-midi
    dit sa moitié par sa place, comme un rendez-vous, et garde la place pour le chantier ; le mot
    reste dans la page pour les lecteurs d'écran, et le téléphone l'écrit. Des heures dans une
    moitié restent écrites."""
    _set_hours()
    _step(site, bureau, technicien, MATIN, MONDAY)
    tuesday = MONDAY + timedelta(days=1)
    _step(site, bureau, technicien, HEURE, tuesday, times=(time(7, 30), time(11)))
    page = pages.as_read(login_client(bureau).get(reverse("planning:week")).content.decode())
    half = '<span class="bar-when bar-when--half"> · <span class="stp-when">Matin</span></span>'
    precise = '<span class="bar-when"> · <span class="stp-when">07:30–11:00</span></span>'
    assert f"Gros œuvre</span>{half}" in page
    assert f"Gros œuvre</span>{precise}" in page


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


@pytest.mark.django_db
@pytest.mark.parametrize("slot", [JOURNEE, APRES_MIDI])
def test_a_worksite_stops_warning_after_the_closing_hour(site, bureau, technicien, slot):
    """Recette R15-1 (D-812) : une urgence du soir n'avertit plus du chantier du jour."""
    _set_hours()
    _step(site, bureau, technicien, slot, TUESDAY, label="Colonnes")
    for start, warned in ((time(16), True), (time(16, 30), False), (time(20), False)):
        visit = factories.planned(
            bureau, [technicien], TUESDAY, "heure", start_time=start, end_time=time(21)
        )
        assert bool(_site_alerts(visit)) is warned, start


# Terrain et carte du jour : les jours qu'occupe le moment (FR-008, revue GStack) -------------


def _site_places(day):
    return [place for place in places.today(day) if place.id.startswith("lieu-s-")]


@pytest.mark.django_db
def test_the_field_week_and_home_skip_a_day_the_moment_does_not_cover(site, bureau, technicien):
    """Une étape « Après-midi » du vendredi au lundi suivant : le samedi, ouvert le matin
    seulement, n'est pas occupé, chez le technicien comme au planning du bureau."""
    _set_hours()
    friday, next_monday = MONDAY + timedelta(days=4), MONDAY + timedelta(days=7)
    _step(site, bureau, technicien, APRES_MIDI, friday, next_monday)
    week = planning.worker_week(technicien, MONDAY, today=MONDAY)
    assert [day.day for day in week.days if day.sites] == [friday]
    on_saturday = planning.worker_lists(technicien, today=SATURDAY)
    assert on_saturday.sites_today == []
    coming = [item for item in on_saturday.coming if isinstance(item, planning.SiteCard)]
    assert [card.day for card in coming] == [next_monday]


@pytest.mark.django_db
def test_whole_day_steps_keep_their_order_of_before_on_the_field_pages(site, bureau, technicien):
    """FR-004 (revue GStack, passe 3) : plusieurs étapes « Toute la journée » le même jour
    gardent l'ordre d'avant la spec 024 (début, fin, étape), pas celui des numéros de chantier."""
    later = make.worksite(bureau, name="Villa Suivante", team=[technicien])
    _step(later, bureau, technicien, JOURNEE, MONDAY - timedelta(days=2), MONDAY, label="Pose")
    _step(site, bureau, technicien, JOURNEE, MONDAY, label="Dépose")
    week = planning.worker_week(technicien, MONDAY, today=MONDAY)
    (monday,) = [day for day in week.days if day.day == MONDAY]
    assert [card.span.step for card in monday.items] == ["Pose", "Dépose"]


@pytest.mark.django_db
def test_the_day_map_writes_the_moment_and_skips_a_day_it_does_not_cover(site, bureau, technicien):
    _set_hours()
    _step(site, bureau, technicien, MATIN, MONDAY)
    _step(site, bureau, technicien, APRES_MIDI, SATURDAY, label="Finitions")
    assert [place.when for place in _site_places(MONDAY)] == ["Matin"]
    assert _site_places(SATURDAY) == []


@pytest.mark.django_db
def test_the_day_map_orders_the_steps_by_their_moment(site, bureau, technicien, technicien_b):
    """Revue GStack (passe 2) : à la carte du jour, les étapes « Toute la journée » d'abord, puis
    chaque lieu selon son début et sa fin, un rendez-vous du matin compris."""
    _set_hours()
    afternoon = _step(site, bureau, technicien, APRES_MIDI, MONDAY, label="Finitions")
    precise = _step(
        site, bureau, technicien, HEURE, MONDAY, times=(time(10), time(11)), label="Essais"
    )
    whole = _step(site, bureau, technicien, JOURNEE, MONDAY, label="Dépose")
    morning = factories.planned(bureau, [technicien_b], MONDAY, "matin")
    found = places.today(MONDAY)
    assert [place.id for place in found] == [
        f"lieu-s-{whole.pk}",
        f"lieu-i-{morning.number}",
        f"lieu-s-{precise.pk}",
        f"lieu-s-{afternoon.pk}",
    ]
    assert [place.when for place in found] == ["Journée", "Matin", "10:00–11:00", "Après-midi"]
