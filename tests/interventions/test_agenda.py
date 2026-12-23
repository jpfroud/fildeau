"""Planning par mois et par jour : calculs et pages (T008, T009, T013, T014).

US1, US2, FR-001 à FR-008, FR-017, FR-020, FR-022, FR-024, SC-002. Données fictives.
"""

from datetime import date, time, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.core.models import SiteSettings, WorkingDay
from apps.interventions import agenda, meetings, planning
from apps.interventions.absences import add_absence
from apps.interventions.models import Assignment, Intervention, Status
from apps.staff.models import HALF_DAY_FIELDS, WorkSchedule
from tests import factories, pages

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 13)  # un dimanche
FIRST = date(2026, 12, 1)
DAY = date(2026, 12, 14)  # un lundi


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(planning, "today", lambda: TODAY)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def set_hours(*, closed=(5, 6), tracked=True):
    """Lundi à vendredi 07:30–12:00 et 13:00–17:00 ; ``closed`` : jours fermés."""
    WorkingDay.objects.bulk_create(
        WorkingDay(weekday=weekday)
        if weekday in closed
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
        pk=1, defaults={"company_name": "", "absences_tracked": tracked}
    )


def absent(worker, actor, start, end=None, period="journee", reason="conge"):
    return add_absence(
        worker=worker,
        start_date=start,
        end_date=end or start,
        period=period,
        reason=reason,
        actor=actor,
    ).absence


def cell_of(month, day):
    return next(cell for week in month.weeks for cell in week if cell.day == day)


def field_worker(make_user, n):
    return make_user(f"tech{n}", "technicien", first_name=f"Prénom{n}", last_name=f"Nom{n:02d}")


# Paramètres ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2027-02", date(2027, 2, 1)),
        ("2000-01", date(2000, 1, 1)),
        ("2100-12", date(2100, 12, 1)),
        (None, FIRST),
        ("", FIRST),
        ("2026-13", FIRST),
        ("1999-12", FIRST),
        ("2101-01", FIRST),
        ("2026-1", FIRST),
        ("２０２６-１１", FIRST),
        ("2026-11-01", FIRST),
    ],
)
def test_month_parameter(value, expected):
    assert agenda.month_from(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-12-16", date(2026, 12, 16)),
        ("2100-12-31", date(2100, 12, 31)),
        (None, TODAY),
        ("2026-02-30", TODAY),
        ("1999-12-31", TODAY),
        ("20261216", TODAY),
        ("2026-W51-1", TODAY),
        ("2026-12-16T08:00", TODAY),
    ],
)
def test_day_parameter(value, expected):
    assert agenda.day_from(value) == expected


# Mois (US1) ------------------------------------------------------------------------------------


def test_month_grid_runs_from_monday_to_sunday():
    month = agenda.month(FIRST)
    days = [cell.day for week in month.weeks for cell in week]
    assert (days[0], days[-1]) == (date(2026, 11, 30), date(2027, 1, 3))
    assert len(month.weeks) == 5 and all(len(week) == 7 for week in month.weeks)
    assert [cell.in_month for cell in month.weeks[0]] == [False] + [True] * 6
    assert [cell.day for week in month.weeks for cell in week if cell.today] == [TODAY]
    assert month.label == "décembre 2026"
    assert month.is_current and month.tab_day == TODAY


@pytest.mark.parametrize(("first", "weeks"), [(date(2027, 2, 1), 4), (date(2027, 8, 1), 6)])
def test_month_grid_has_four_to_six_weeks(first, weeks):
    month = agenda.month(first)
    assert len(month.weeks) == weeks
    assert not month.is_current and month.tab_day == first


def test_month_links_stay_within_the_admitted_years():
    assert agenda.month(date(2000, 1, 1)).previous is None
    assert agenda.month(date(2000, 1, 1)).next == date(2000, 2, 1)
    assert agenda.month(date(2100, 12, 1)).next is None
    assert agenda.month(FIRST).previous == date(2026, 11, 1)
    assert agenda.month(FIRST).next == date(2027, 1, 1)


def test_busy_then_absent_markers_in_name_order(bureau, technicien, technicien_b, make_user):
    other = make_user("aline", "technicien", first_name="Aline", last_name="Zed")
    factories.planned(bureau, [technicien, other], DAY, "matin")
    absent(technicien_b, bureau, DAY, DAY + timedelta(days=1))
    month = agenda.month(FIRST)
    cell = cell_of(month, DAY)
    assert [(chip.initials, chip.absent) for chip in cell.chips] == [
        ("TT", False),
        ("AZ", False),
        ("LL", True),
    ]
    assert cell.sentence == (
        "lundi 14.12.2026 : en intervention : Tom Terrain, Aline Zed ; absence : Lou Lavabo."
    )
    assert [chip.absent for chip in cell_of(month, DAY + timedelta(days=1)).chips] == [True]
    assert cell_of(month, TODAY).sentence == "dimanche 13.12.2026 : aucune intervention ni absence."
    assert [marker.name for marker in month.legend] == ["Lou Lavabo", "Tom Terrain", "Aline Zed"]


def test_a_worker_busy_and_absent_the_same_day_has_one_full_marker(bureau, technicien):
    factories.planned(bureau, [technicien], DAY, "matin")
    absent(technicien, bureau, DAY, period="apres_midi")
    cell = cell_of(agenda.month(FIRST), DAY)
    assert [(chip.initials, chip.absent) for chip in cell.chips] == [("TT", False)]


def test_a_multi_day_appointment_marks_each_day(bureau, technicien):
    factories.planned(bureau, [technicien], DAY, "journee", end=DAY + timedelta(days=2))
    month = agenda.month(FIRST)
    marked = [cell.day for week in month.weeks for cell in week if cell.chips]
    assert marked == [DAY, DAY + timedelta(days=1), DAY + timedelta(days=2)]


def test_an_absence_across_two_months_shows_in_both(bureau, technicien):
    absent(technicien, bureau, date(2026, 11, 27), date(2026, 12, 2))
    december = agenda.month(FIRST)
    marked = [cell.day for week in december.weeks for cell in week if cell.chips]
    assert marked == [date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2)]
    november = agenda.month(date(2026, 11, 1))
    marked = [cell.day for week in november.weeks for cell in week if cell.chips]
    assert marked == [date(2026, 11, d) for d in (27, 28, 29, 30)] + [
        date(2026, 12, 1),
        date(2026, 12, 2),
    ]


def test_same_statuses_as_the_week(bureau, technicien, technicien_b):
    cancelled = factories.planned(bureau, [technicien], DAY)
    factories.force_status(cancelled, Status.ANNULEE)
    done = factories.planned(bureau, [technicien_b], DAY, "apres_midi")
    factories.force_status(done, Status.TERMINEE)
    factories.intervention(bureau)  # à planifier : jamais au planning
    assert [chip.initials for chip in cell_of(agenda.month(FIRST), DAY).chips] == ["LL"]


def test_at_most_four_markers_then_more(bureau, make_user):
    workers = [field_worker(make_user, n) for n in range(6)]
    factories.planned(bureau, workers, DAY, "journee")
    cell = cell_of(agenda.month(FIRST), DAY)
    assert [chip.extra for chip in cell.chips] == [False] * 4 + [True] * 2
    assert cell.more == 2 and cell.more_wide == 0
    assert "Prénom5 Nom05" in cell.sentence


def test_two_rows_of_four_on_the_tablet_then_more(bureau, make_user):
    """TAB-F12 (look-c n° 10) : huit repères lus, les quatre derniers pour la tablette."""
    workers = [field_worker(make_user, n) for n in range(10)]
    factories.planned(bureau, workers, DAY, "journee")
    cell = cell_of(agenda.month(FIRST), DAY)
    assert len(cell.chips) == 8 and sum(chip.extra for chip in cell.chips) == 4
    assert cell.more == 6 and cell.more_wide == 2


def test_closed_days_only_when_hours_are_set():
    assert not any(cell.closed for week in agenda.month(FIRST).weeks for cell in week)
    assert not agenda.month(FIRST).hours_set
    set_hours()
    month = agenda.month(FIRST)
    assert month.hours_set
    assert [cell.closed for cell in month.weeks[1]] == [False] * 5 + [True, True]
    assert cell_of(month, TODAY).sentence.startswith("dimanche 13.12.2026, jour fermé :")


# Jour (US2, US4) -------------------------------------------------------------------------------


def test_day_visits_in_the_order_of_the_week(bureau, technicien, technicien_b):
    afternoon = factories.planned(bureau, [technicien], DAY, "apres_midi")
    hours = factories.planned(
        bureau, [technicien_b], DAY, "heure", start_time=time(8), end_time=time(10)
    )
    morning = factories.planned(bureau, [technicien, technicien_b], DAY, "matin")
    view = agenda.day(DAY)
    assert [visit.intervention for visit in view.visits] == [morning, hours, afternoon]
    # TAB-G9 : « Matin » en gras, « heure non précisée » en petit dessous.
    assert [(visit.when, visit.when_note) for visit in view.visits] == [
        ("Matin", "heure non précisée"),
        ("08:00–10:00", ""),
        ("Après-midi", "heure non précisée"),
    ]
    assert [marker.name for marker in view.visits[0].people] == ["Lou Lavabo", "Tom Terrain"]


def test_two_appointments_of_one_person_at_the_same_hour_are_both_marked(
    bureau, technicien, technicien_b
):
    """N-G2 : les deux rendez-vous en rouge, pour la personne prise deux fois seulement."""
    first = factories.planned(
        bureau, [technicien, technicien_b], DAY, "heure", start_time=time(8), end_time=time(10)
    )
    second = factories.planned(
        bureau, [technicien], DAY, "heure", start_time=time(9), end_time=time(11)
    )
    after = factories.planned(
        bureau, [technicien], DAY, "heure", start_time=time(11), end_time=time(12)
    )
    clashes = {visit.intervention: visit.clashes for visit in agenda.day(DAY).visits}
    assert clashes == {first: {technicien.pk}, second: {technicien.pk}, after: frozenset()}


def test_day_page_puts_the_list_first_and_writes_the_clash(office, bureau, technicien):
    """Recette R24-2 (D-636, change la décision 26) : la liste du jour d'abord, « Qui est
    disponible » après (à droite dès 80rem, par la feuille de style) ; N-G2 : la phrase écrite
    sous la rangée, jamais la couleur seule."""
    for start in (8, 9):
        factories.planned(
            bureau, [technicien], DAY, "heure", start_time=time(start), end_time=time(start + 2)
        )
    html = office.get(reverse("planning:day"), {"jour": DAY.isoformat()}).content.decode()
    assert html.index('id="rendez-vous"') < html.index('id="disponibilites"')
    assert html.count('class="visit--clash"') == 2
    assert html.count("Tom Terrain : deux rendez-vous à la même heure") == 2


def test_day_states_without_hours_never_say_available(bureau, technicien, technicien_b):
    factories.planned(bureau, [technicien], DAY, "heure", start_time=time(8), end_time=time(10))
    view = agenda.day(DAY)
    assert not view.hours_set and not view.tracked
    lines = {worker.marker.name: [line.text for line in worker.lines] for worker in view.workers}
    # N-G2 : journée impossible à calculer ; jamais « Rien de planifié », qui la disait libre.
    assert lines == {
        "Lou Lavabo": ["Disponibilité inconnue"],
        "Tom Terrain": ["En intervention 08:00–10:00"],
    }


def test_day_states_with_hours_and_confirmed_absences(bureau, technicien, technicien_b):
    set_hours()
    factories.planned(bureau, [technicien], DAY, "heure", start_time=time(8), end_time=time(10))
    absent(technicien_b, bureau, DAY, period="matin", reason="formation")
    view = agenda.day(DAY)
    lines = {worker.marker.name: [line.text for line in worker.lines] for worker in view.workers}
    assert lines == {
        "Lou Lavabo": ["Absent le matin", "Disponible 13:00–17:00"],
        "Tom Terrain": [
            "En intervention 08:00–10:00",
            "Disponible 07:30–08:00, 10:00–12:00, 13:00–17:00",
        ],
    }
    assert view.workers[1].lines[0].number  # lien vers la demande


def _works_only(person, author, valid_from, *worked):
    """Jours de travail : seulement ces demi-journées (« monday_morning »…)."""
    return WorkSchedule.objects.create(
        employee=person,
        valid_from=valid_from,
        created_by=author,
        **{name: name in worked for name in HALF_DAY_FIELDS},
    )


def test_day_follows_the_work_days_of_part_timers(bureau, direction, technicien, technicien_b):
    """Lot F6 (US6, D-268) : « Disponible » seulement dans les demi-journées travaillées ;
    « Ne travaille pas » un jour sans demi-journée, dit aussi avant une intervention ce jour-là
    (recette R28-21, D-831)."""
    set_hours()
    _works_only(technicien, direction, DAY - timedelta(days=7), "tuesday_morning")
    _works_only(technicien_b, direction, DAY, "monday_morning")
    lines = {
        worker.marker.name: [line.text for line in worker.lines]
        for worker in agenda.day(DAY).workers
    }
    assert lines == {
        "Lou Lavabo": ["Disponible 07:30–12:00"],
        "Tom Terrain": ["Ne travaille pas"],
    }
    factories.planned(bureau, [technicien], DAY, "heure", start_time=time(18), end_time=time(19))
    lines = {
        worker.marker.name: [line.text for line in worker.lines]
        for worker in agenda.day(DAY).workers
    }
    assert lines["Tom Terrain"] == ["Ne travaille pas", "En intervention 18:00–19:00"]
    # Avant le réglage de Lou : toutes ses demi-journées.
    before = DAY - timedelta(days=7)
    lines = {
        worker.marker.name: [line.text for line in worker.lines]
        for worker in agenda.day(before).workers
    }
    assert lines["Lou Lavabo"] == ["Disponible 07:30–12:00, 13:00–17:00"]
    assert lines["Tom Terrain"] == ["Ne travaille pas"]


def test_a_closed_day_stays_out_of_hours_for_a_part_timer(bureau, direction, technicien):
    set_hours()
    _works_only(technicien, direction, DAY - timedelta(days=30), "monday_morning")
    assert [line.text for line in agenda.day(TODAY).workers[0].lines] == ["Hors horaires"]


def test_day_closed(bureau, technicien):
    set_hours()
    view = agenda.day(TODAY)
    assert view.closed
    assert [line.text for line in view.workers[0].lines] == ["Hors horaires"]


def test_day_lists_deactivated_or_former_field_workers_only_with_their_lines(
    bureau, technicien, technicien_b, make_user
):
    set_hours()
    factories.planned(bureau, [technicien, technicien_b], DAY, "matin")
    make_user("ancien", "technicien", is_active=False, first_name="Ancien", last_name="Compte")
    technicien.is_active = False
    technicien.save()
    technicien_b.is_field_worker = False
    technicien_b.save()
    view = agenda.day(DAY)
    found = {
        worker.marker.name: (worker.marker.note, [line.kind for line in worker.lines])
        for worker in view.workers
    }
    assert found == {
        "Lou Lavabo": ("n'intervient plus sur le terrain", ["intervention"]),
        "Tom Terrain": ("compte désactivé", ["intervention"]),
    }


def test_day_links_stay_within_the_admitted_years():
    assert agenda.day(date(2000, 1, 1)).previous is None
    assert agenda.day(date(2100, 12, 31)).next is None
    view = agenda.day(DAY)
    assert (view.previous, view.next, view.is_today) == (
        DAY - timedelta(1),
        DAY + timedelta(1),
        False,
    )


# Pages -----------------------------------------------------------------------------------------


def test_month_page(office, bureau, technicien, technicien_b):
    factories.planned(bureau, [technicien], DAY)
    absent(technicien_b, bureau, DAY)
    page = office.get(reverse("planning:month"), {"mois": "2026-12"}).content.decode()
    assert "Décembre 2026" in page
    assert f'href="{reverse("planning:day")}?jour=2026-12-14"' in page
    # Le nom entier dans le repère, plus « Tom T. » (I-21, FR-029, D-520).
    assert (
        '<span class="chip chip--blue"><span class="chip-initials">TT</span>'
        '<span class="chip-name">Tom Terrain</span></span>'
    ) in page
    assert "chip--absent" in page
    assert "lundi 14.12.2026 : en intervention : Tom Terrain ; absence : Lou Lavabo." in page
    assert "?mois=2026-11" in page and "?mois=2027-01" in page
    assert 'aria-current="date"' in page  # aujourd'hui, dans le mois en cours
    assert '<a href="/planning/mois/?mois=2026-12" aria-current="page">Mois</a>' in page
    assert "Mois en cours" not in page
    assert "Repère en pointillé : absent." in page


def test_menu_planning_opens_the_month_and_stays_current(office):
    page = office.get(reverse("planning:day"), {"jour": "2026-12-16"}).content.decode()
    month = reverse("planning:month")
    # Lot F8 (D-282) : le libellé dans son propre élément, la pastille « à planifier » à côté.
    link = f'<a class="nav-link i-calendar" href="{month}" aria-current="page"'
    assert link in page
    assert '<span class="nav-text">Planning</span>' in page
    for name, label in (("month", "Mois"), ("week", "Semaine"), ("absences", "Absences")):
        assert f">{label}</a>" in page, name
    assert '?jour=2026-12-16" aria-current="page">Jour</a>' in page
    assert "?semaine=2026-12-16" in page and "?mois=2026-12" in page


@pytest.mark.parametrize("value", ["2026-13", "abc", "1999-01"])
def test_invalid_month_shows_the_current_month(office, value):
    response = office.get(reverse("planning:month"), {"mois": value})
    assert response.status_code == 200
    assert "Décembre 2026" in response.content.decode()


@pytest.mark.parametrize("value", ["2026-02-30", "abc", "2101-01-01"])
def test_invalid_day_shows_today(office, value):
    response = office.get(reverse("planning:day"), {"jour": value})
    assert response.status_code == 200
    assert "Dimanche 13.12.2026" in response.content.decode()


def test_day_page(office, bureau, technicien):
    urgent = factories.planned(
        bureau, [technicien], DAY, "heure", start_time=time(8), end_time=time(10), priority="urgent"
    )
    page = office.get(reverse("planning:day"), {"jour": "2026-12-14"}).content.decode()
    assert "Lundi 14.12.2026" in page
    assert f'href="{reverse("interventions:detail", args=[urgent.number])}"' in page
    assert "Urgent" in page and "Planifiée" in page
    assert urgent.location.building.street_line in page
    assert "chip--blue" in page and "Tom Terrain" in page
    assert "En intervention 08:00–10:00" in page
    assert "Horaires non renseignés" in page
    assert "La Direction les saisit dans «&nbsp;Paramètres&nbsp;»." in page
    assert f'href="{reverse("working_hours")}"' not in page
    # Même barre que la semaine et le tableau de bord (D-137) : rouge et alerte si urgente.
    assert '<span class="bar visit-bar bar--urgent"><a class="bar-link i-alert"' in page
    # La nature, le tiret et la rue dans leurs propres éléments (I-21, FR-029, D-520).
    building = urgent.location.building
    street = f"{building.street}\u00a0{building.number}"  # le numéro avec sa rue
    bar = f'Dépannage<span class="bar-dash"> – </span></span><span class="bar-street">{street}'
    assert bar in page
    assert "?jour=2026-12-13" in page and "?jour=2026-12-15" in page and ">Aujourd'hui</a>" in page
    assert f'href="{reverse("planning:absences")}?jour=2026-12-14"' in page
    content = page[page.index("<main") :]  # le menu du bureau nomme « À facturer »
    pages.assert_absent(content, ("chf", "factur", "prix"), ignore_case=True)


def test_day_page_without_appointments(office):
    page = office.get(reverse("planning:day"), {"jour": "2026-12-14"}).content.decode()
    assert "Aucun rendez-vous ce jour." in page
    assert "Aucun intervenant pour le moment" in page
    # Le lien vers « Employés », où la Direction coche « intervient sur le terrain » (D-535).
    assert f'<a href="{reverse("staff:list")}">Employés</a>' in page


def test_direction_gets_a_link_to_settle_the_banner(login_client, direction, technicien):
    page = login_client(direction).get(reverse("planning:day")).content.decode()
    assert f'href="{reverse("working_hours")}">Saisir les horaires</a>' in page
    set_hours(tracked=False)
    page = login_client(direction).get(reverse("planning:day")).content.decode()
    assert "Absences non confirmées" in page and "Horaires non renseignés" not in page
    assert "Confirmer dans les paramètres" in page


def test_week_rows_carry_the_worker_marker(office, bureau, technicien):
    factories.planned(bureau, [technicien], DAY)
    page = office.get(reverse("planning:week"), {"semaine": "2026-12-14"}).content.decode()
    chip = '<span class="chip chip--blue" aria-hidden="true">TT</span>'
    assert f'{chip}<span class="worker-name">Tom Terrain</span>' in page
    assert '?semaine=2026-12-14" aria-current="page">Semaine</a>' in page


def test_home_today_tile_opens_the_day(office):
    page = office.get("/").content.decode()
    assert f'<a class="tile" href="{reverse("planning:day")}">' in page


# Nombre de lectures fixe (SC-002) --------------------------------------------------------------


def _plan_directly(actor, workers, count):
    """``count`` interventions planifiées dans le mois, sans passer par le service (rapide)."""
    requester, location = factories.requester(), factories.location()
    for n in range(count):
        item = factories.intervention(actor, requester_=requester, location_=location)
        day = FIRST + timedelta(days=n % 31)
        Intervention.objects.filter(pk=item.pk).update(
            status=Status.PLANIFIEE,
            appointment_start_date=day,
            appointment_end_date=day,
            appointment_slot="journee",
        )
        Assignment.objects.create(
            intervention=item, worker=workers[n % len(workers)], assigned_by=actor
        )


def _queries(client, name, params):
    client.get(reverse(name), params)  # première visite : couleurs attribuées une fois
    with CaptureQueriesContext(connection) as captured:
        response = client.get(reverse(name), params)
    assert response.status_code == 200
    return len(captured)


def _meet(actor, people, day, n):
    """Un rendez-vous simple de ces personnes, par le service (spécification 025)."""
    meetings.create_meeting(
        actor=actor,
        people=people,
        title=f"Séance {n}",
        kind="seance",
        start_date=day,
        end_date=None,
        slot="matin" if n % 2 else "apres_midi",
        start_time=None,
        end_time=None,
        place="",
        note="",
    )


def test_month_and_day_read_a_fixed_number_of_times(office, bureau, technicien, make_user):
    """Avec des rendez-vous et des personnes du bureau (relecture de f4 n° 9) : la semaine, le mois
    et le jour lisent autant de fois pour 2 personnes que pour 16."""
    set_hours()
    pages = (
        ("planning:month", {"mois": "2026-12"}),
        ("planning:day", {"jour": "2026-12-14"}),
        ("planning:week", {"semaine": "2026-12-14"}),
    )
    _plan_directly(bureau, [technicien], 1)
    _meet(bureau, [technicien, bureau], date(2026, 12, 14), 1)  # le jour montré a le sien
    small = [_queries(office, name, params) for name, params in pages]
    workers = [technicien] + [field_worker(make_user, n) for n in range(9)]
    _plan_directly(bureau, workers, 299)
    for worker in workers[1:4]:
        absent(worker, bureau, date(2026, 12, 21), date(2026, 12, 23))
    desk = [make_user(f"bureau{n}", first_name="Bureau", last_name=f"N{n}") for n in range(5)]
    for n, day in enumerate((14, 15, 16, 17, 18)):
        _meet(bureau, [*workers[n : n + 3], *desk[n:], bureau], date(2026, 12, day), n)
    large = [_queries(office, name, params) for name, params in pages]
    assert large == small
