"""Chantiers au planning et à l'accueil du terrain (lot F5, spec 011, US5, FR-020 à FR-025,
D-271, D-272, D-275). Un lundi fixe ; aucun calendrier de l'entreprise sauf posé ici."""

import re
from datetime import UTC, date, datetime, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import SiteSettings, WorkingDay
from apps.interventions import agenda, closures, planning
from apps.interventions.absences import planning_alerts
from apps.interventions.models import Absence, Status
from apps.worksites import late, services
from apps.worksites.provider import deadlines
from tests import factories, pages
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, SATURDAY = (MONDAY + timedelta(days=n) for n in range(1, 6))
NEXT_MONDAY = MONDAY + timedelta(days=7)


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    # 9 h à Zurich, un lundi.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


@pytest.fixture
def site(bureau, technicien):
    return make.worksite(bureau, name="Villa des Essais", team=[technicien])


def _closed(*days):
    return lambda start, end: closures.ClosedDays(dict.fromkeys(days, "Fermeture"))


def _site_bars(week, worker):
    row = next(row for row in week.rows if row.worker == worker)
    return [bar for bar in row.bars if bar.site]


def set_hours():
    """Lundi à vendredi 07:30–12:00 et 13:00–17:00, absences confirmées."""
    WorkingDay.objects.bulk_create(
        WorkingDay(weekday=weekday)
        if weekday >= 5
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


# Semaine du bureau --------------------------------------------------------------------------


def test_a_step_is_a_green_bar_on_its_team_rows(site, bureau, technicien, technicien_b):
    make.step(site, bureau, label="Dépose", start=MONDAY, end=WEDNESDAY, team=[technicien])
    week = planning.office_week(MONDAY, today=MONDAY)
    [bar] = _site_bars(week, technicien)
    assert (bar.start, bar.before, bar.after, bar.site.late) == (1, False, False, False)
    assert bar.span >= 6  # lundi matin au mercredi soir
    assert bar.label == "Chantier Villa des Essais – Dépose"
    assert bar.site.rank == "Étape 1 sur 1"
    assert _site_bars(week, technicien_b) == []
    assert len(week.shown) == 5  # jamais une colonne de plus pour une étape


def test_a_step_over_the_weekend_continues_next_week(site, bureau, technicien):
    make.step(site, bureau, start=THURSDAY, end=NEXT_MONDAY, team=[technicien])
    [bar] = _site_bars(planning.office_week(MONDAY, today=MONDAY), technicien)
    assert (bar.start, bar.after) == (7, True)
    [bar] = _site_bars(planning.office_week(NEXT_MONDAY, today=MONDAY), technicien)
    assert (bar.start, bar.before) == (1, True)


def test_a_step_on_closed_days_only_stays_with_a_closed_bar(site, bureau, technicien):
    """Recette R28-2 (D-629) : une étape dont tous les jours sont fermés reste au planning,
    sur ses jours, « Fermé » ; elle n'occupe toujours aucun jour (D-271)."""
    make.step(site, bureau, label="Samedi", start=SATURDAY, team=[technicien])
    make.step(site, bureau, label="Fermé", start=TUESDAY, team=[technicien])
    make.step(site, bureau, label="Ouvert", start=WEDNESDAY, team=[technicien])
    with closures.use(_closed(TUESDAY)):
        week = planning.office_week(MONDAY, today=MONDAY)
    bars = _site_bars(week, technicien)
    assert [(bar.site.step, bar.closed) for bar in bars] == [
        ("Fermé", True),
        ("Ouvert", False),
        ("Samedi", True),
    ]
    assert len(week.shown) == 6  # le samedi de l'étape fermée est montré
    days = {found.day: found for found in week.by_day}
    assert [(site.span.step, site.closed) for site in days[TUESDAY].sites] == [("Fermé", True)]


def test_a_late_step_is_red(site, bureau, technicien):
    make.step(site, bureau, start=MONDAY, end=TUESDAY, team=[technicien])
    [bar] = _site_bars(planning.office_week(MONDAY, today=WEDNESDAY), technicien)
    assert bar.site.late


def test_removed_steps_and_cancelled_worksites_leave_the_planning(site, bureau, technicien):
    step = make.step(site, bureau, start=MONDAY, team=[technicien])
    other = make.worksite(bureau, name="Annulé", team=[technicien])
    make.step(other, bureau, start=TUESDAY, team=[technicien])
    services.cancel(other, actor=bureau)
    assert len(_site_bars(planning.office_week(MONDAY, today=MONDAY), technicien)) == 1
    services.remove_step(step, actor=bureau)
    assert _site_bars(planning.office_week(MONDAY, today=MONDAY), technicien) == []


def test_week_page_draws_the_bar_and_links_the_worksite(office, site, bureau, technicien):
    make.step(site, bureau, label="Dépose", start=MONDAY, end=TUESDAY, team=[technicien])
    for name in ("planning:week", "home"):
        page = office.get(reverse(name)).content.decode()
        # Rallongée pour son nom (décision 28) : la vraie durée en plein, la rallonge sans cadre
        # ni fond (D-633) ; sous 1024 px, ses deux jours entiers (D-634).
        assert re.search(
            r'<li class="bar ws-bar at-1 span-\d+ dat-1 dsp-4(?: bar--extended fill-\d+)?">', page
        ), name
        assert f'href="{reverse("worksites:detail", args=[site.number])}"' in page
        assert "Villa des Essais – Dépose" in page


def test_a_late_bar_is_not_shown_by_colour_alone(office, site, bureau, technicien, monkeypatch):
    # Mercredi : l'étape de lundi à mardi est en retard (FR-030).
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 16, 8, 0, tzinfo=UTC))
    make.step(site, bureau, label="Dépose", start=MONDAY, end=TUESDAY, team=[technicien])
    late_bar = re.compile(
        r'<li class="bar ws-bar[^"]* ws-bar--late">\s*<a class="bar-link i-alert" href="[^"]+" '
        r'title="[^"]* · En retard">'
    )
    for name in ("planning:week", "home"):
        page = office.get(reverse(name)).content.decode()
        assert late_bar.search(page), name
        assert '<strong class="bar-urgent">En retard</strong>' in page, name


# Jour et mois --------------------------------------------------------------------------------


def test_on_site_is_never_available(site, bureau, technicien, technicien_b):
    set_hours()
    make.step(site, bureau, label="Dépose", start=MONDAY, end=TUESDAY, team=[technicien])
    view = agenda.day(MONDAY)
    lines = {worker.marker.name: [line.text for line in worker.lines] for worker in view.workers}
    assert lines["Tom Terrain"] == ["Sur chantier : Villa des Essais – Dépose"]
    assert lines["Lou Lavabo"] == ["Disponible 07:30–12:00, 13:00–17:00"]
    [line] = view.workers[1].lines
    assert (line.kind, line.number) == ("ws-site", site.number)


def test_day_page_links_the_worksite(office, site, bureau, technicien):
    make.step(site, bureau, start=MONDAY, team=[technicien])
    page = pages.as_read(
        office.get(reverse("planning:day"), {"jour": "2026-12-14"}).content.decode()
    )
    url = reverse("worksites:detail", args=[site.number])
    assert (
        f'<li class="ws-site">Sur chantier : Villa des Essais – Gros œuvre · <a href="{url}">'
        in page
    )


def test_month_marks_who_is_on_a_worksite(office, site, bureau, technicien):
    make.step(site, bureau, start=MONDAY, end=TUESDAY, team=[technicien])
    month = agenda.month(date(2026, 12, 1), today=MONDAY)
    cells = {cell.day: cell for week in month.weeks for cell in week}
    assert [marker.name for marker in cells[MONDAY].on_site] == ["Tom Terrain"]
    assert "sur chantier : Tom Terrain" in cells[TUESDAY].sentence
    assert cells[WEDNESDAY].on_site == []
    page = office.get(reverse("planning:month"), {"mois": "2026-12"}).content.decode()
    # D-521 : le repère « sur chantier » porte un casque ; sa couleur seule était celle d'une
    # personne (R-13 de la relecture sur iPhone).
    assert "ws-chip i-helmet" in page and "Repère avec un casque : sur chantier." in page


def test_busy_wins_over_on_site_in_the_month(site, bureau, technicien):
    make.step(site, bureau, start=MONDAY, team=[technicien])
    factories.planned(bureau, [technicien], MONDAY, "matin")
    cell = next(
        cell
        for week in agenda.month(date(2026, 12, 1), today=MONDAY).weeks
        for cell in week
        if cell.day == MONDAY
    )
    assert [m.name for m in cell.busy] == ["Tom Terrain"] and cell.on_site == []


# Table commune des jours occupés (D-271, revue R1) -----------------------------------------

CLOSED_CASES = [
    # Étape (début, fin), fermeture posée (ou aucune), jour fermé contrôlé.
    pytest.param(MONDAY, WEDNESDAY, TUESDAY, TUESDAY, id="fermeture-au-milieu"),
    pytest.param(FRIDAY, NEXT_MONDAY, None, SATURDAY, id="samedi-non-travaille"),
]


@pytest.mark.parametrize(("start", "end", "closure", "closed_day"), CLOSED_CASES)
def test_a_closed_day_is_never_on_site(
    login_client, site, bureau, technicien, monkeypatch, start, end, closure, closed_day
):
    set_hours()
    make.step(site, bureau, label="Dépose", start=start, end=end, team=[technicien])
    with closures.use(_closed(*([closure] if closure else []))):
        day = agenda.day(closed_day, today=MONDAY)
        [worker] = [worker for worker in day.workers if worker.marker.name == "Tom Terrain"]
        assert not any("Sur chantier" in line.text for line in worker.lines)
        cells = {
            cell.day: cell
            for week in agenda.month(date(2026, 12, 1), today=MONDAY).weeks
            for cell in week
        }
        assert cells[closed_day].on_site == []
        assert [marker.name for marker in cells[start].on_site] == ["Tom Terrain"]
        week = planning.worker_week(technicien, MONDAY, today=MONDAY)
        assert closed_day not in [shown.day for shown in week.days]
        assert len(_site_bars(planning.office_week(MONDAY, today=MONDAY), technicien)) == 1
        # Accueil du technicien le jour fermé : aucun chantier ce jour-là.
        at_nine = datetime.combine(closed_day, time(8), tzinfo=UTC)
        monkeypatch.setattr(timezone, "now", lambda: at_nine)
        page = login_client(technicien).get(reverse("home")).content.decode()
        assert _tiles(page)["Chantier"] == "0"


def test_a_step_on_closed_days_only_shows_on_its_sheet_and_deadlines(
    office, field, site, bureau, technicien
):
    set_hours()
    make.step(site, bureau, label="Samedi", start=SATURDAY, team=[technicien])
    day = agenda.day(SATURDAY, today=MONDAY)
    assert not any("Sur chantier" in line.text for worker in day.workers for line in worker.lines)
    assert any(
        line.text == "Fermé : chantier Villa des Essais – Samedi, à déplacer"
        for worker in day.workers
        for line in worker.lines
    )
    cells = {
        cell.day: cell
        for week in agenda.month(date(2026, 12, 1), today=MONDAY).weeks
        for cell in week
    }
    # Recette R28-2 (D-629) : au planning du bureau, l'étape fermée reste, « fermé, à déplacer ».
    [marker] = cells[SATURDAY].on_site
    assert cells[SATURDAY].on_site_name(marker) == "Tom Terrain (fermé, à déplacer)"
    assert planning.worker_week(technicien, MONDAY, today=MONDAY).days == []
    assert "ws-job" not in field.get(reverse("home")).content.decode()
    assert [line.step for line in deadlines(MONDAY)] == ["Samedi"]
    assert "Samedi" in office.get(reverse("worksites:detail", args=[site.number])).content.decode()
    assert site.name in office.get(reverse("worksites:list")).content.decode()


def test_a_step_without_team_has_no_bar_but_stays_due(site, bureau):
    before = MONDAY - timedelta(days=7)
    step = make.step(site, bureau, label="Sans équipe", start=before, end=before + timedelta(2))
    week = planning.office_week(before, today=MONDAY)
    assert not any(bar.site for row in week.rows for bar in row.bars)
    assert [line.step for line in deadlines(MONDAY)] == ["Sans équipe"]
    assert late.pending(MONDAY).filter(pk=step.pk).exists()


def test_on_site_keeps_the_absence_and_the_intervention_lines(site, bureau, technicien, direction):
    # FR-021 : les lignes d'absence et d'intervention du même jour restent affichées.
    set_hours()
    make.step(site, bureau, label="Dépose", start=MONDAY, team=[technicien])
    factories.planned(bureau, [technicien], MONDAY, "matin")
    Absence.objects.create(
        worker=technicien,
        start_date=MONDAY,
        end_date=MONDAY,
        period="apres_midi",
        reason="formation",
        created_by=direction,
    )
    [worker] = [
        worker for worker in agenda.day(MONDAY).workers if worker.marker.name == "Tom Terrain"
    ]
    texts = [line.text for line in worker.lines]
    assert "Sur chantier : Villa des Essais – Dépose" in texts
    # « Absent » sans son motif, au planning (recette R28-8, D-830).
    assert "Absent l'après-midi" in texts, texts
    assert len(texts) >= 3, texts


# Alerte au moment de planifier (D-275) ------------------------------------------------------


def test_planning_on_a_worksite_day_warns(site, bureau, technicien):
    make.step(site, bureau, label="Colonnes", start=MONDAY, end=WEDNESDAY, team=[technicien])
    intervention = factories.planned(bureau, [technicien], TUESDAY, "matin")
    alerts = planning_alerts(intervention)
    assert alerts == [
        f"Attention : Tom Terrain est sur le chantier {site.number} Villa des Essais "
        "(étape « Colonnes ») le mardi 15.12.2026."
    ]
    elsewhere = factories.planned(bureau, [technicien], THURSDAY, "matin")
    assert planning_alerts(elsewhere) == []


def _site_alerts(intervention):
    return [alert for alert in planning_alerts(intervention) if "sur le chantier" in alert]


def test_no_worksite_alert_on_a_closed_day_a_cancelled_worksite_or_a_removed_step(
    site, bureau, technicien
):
    step = make.step(site, bureau, label="Colonnes", start=MONDAY, end=WEDNESDAY, team=[technicien])
    tuesday = factories.planned(bureau, [technicien], TUESDAY, "matin")
    with closures.use(_closed(TUESDAY)):
        assert _site_alerts(tuesday) == []
    assert len(_site_alerts(tuesday)) == 1
    services.remove_step(step, actor=bureau)
    assert _site_alerts(tuesday) == []
    other = make.worksite(bureau, name="Annulé", team=[technicien])
    make.step(other, bureau, start=TUESDAY, team=[technicien])
    services.cancel(other, actor=bureau)
    assert _site_alerts(tuesday) == []


def test_the_alert_never_blocks_planning(office, site, bureau, technicien):
    make.step(site, bureau, label="Colonnes", start=MONDAY, end=WEDNESDAY, team=[technicien])
    request_ = factories.intervention(bureau)
    payload = {
        "start_date": "2026-12-15",
        "end_date": "",
        "slot": "matin",
        "start_time": "",
        "end_time": "",
        "workers": [technicien.pk],
        "version": request_.version,
    }
    response = office.post(reverse("interventions:plan", args=[request_.number]), payload)
    assert response.status_code == 302
    request_.refresh_from_db()
    assert request_.status == Status.PLANIFIEE
    page = office.get(response.url).content.decode()
    assert f"est sur le chantier {site.number} Villa des Essais" in page


# Accueil et semaine du technicien -----------------------------------------------------------


def _tiles(page):
    pattern = r'<span class="count">([^<]+)</span> <span class="label">([^<]+)</span>'
    return {label: count for count, label in re.findall(pattern, page)}


def test_home_counts_the_worksites_of_the_day(field, site, bureau, technicien):
    make.step(site, bureau, label="Dépose", start=MONDAY, end=TUESDAY, team=[technicien])
    make.step(site, bureau, label="Colonnes", start=MONDAY, team=[technicien])
    other = make.worksite(bureau, name="Immeuble Essai", team=[technicien])
    make.step(other, bureau, start=WEDNESDAY, team=[technicien])
    page = field.get(reverse("home")).content.decode()
    assert _tiles(page)["Chantier"] == "1"
    start = page.index('id="mes-interventions"')
    today = page[start : page.index("<h2", start)]
    assert today.count('class="job ws-job"') == 2
    assert "Étape 1 sur 2" in today and "Étape 2 sur 2" in today
    # Les segments ne sont jamais la couleur seule (FR-072) : leurs nombres sont lus.
    assert today.count('<span class="visually-hidden"> (2 en cours)</span>') == 2


def test_coming_steps_come_before_interventions_of_the_same_day(field, site, bureau, technicien):
    factories.planned(bureau, [technicien], WEDNESDAY, "matin")
    make.step(site, bureau, label="Finitions", start=WEDNESDAY, team=[technicien])
    make.step(site, bureau, label="Plus tard", start=FRIDAY, team=[technicien])
    page = field.get(reverse("field:planning")).content.decode()
    coming = page[page.index('id="a-venir"') :]
    first, job, last = (
        coming.index("Finitions"),
        coming.index("Dépannage"),
        coming.index("Plus tard"),
    )
    assert first < job < last


def test_late_steps_are_not_finished_yet(field, site, bureau, technicien):
    make.step(site, bureau, label="Dépose", start=MONDAY - timedelta(days=7), team=[technicien])
    done = make.step(
        site, bureau, label="Faite", start=MONDAY - timedelta(days=6), team=[technicien]
    )
    make.finish(done, technicien)
    page = field.get(reverse("home")).content.decode()
    assert _tiles(page)["Pas terminées"] == "1"
    assert "Étape en retard&nbsp;: terminez-la sur la fiche du chantier" in page
    assert 'class="job ws-job ws-job--late"' in page and "Faite" not in page


def test_week_cards_follow_occupied_days(field, site, bureau, technicien):
    make.step(site, bureau, label="Dépose", start=MONDAY, end=WEDNESDAY, team=[technicien])
    with closures.use(_closed(TUESDAY)):
        week = planning.worker_week(technicien, MONDAY, today=MONDAY)
    assert [day.day for day in week.days] == [MONDAY, WEDNESDAY]
    page = field.get(reverse("field:week")).content.decode()
    assert page.count('class="job ws-job"') == 3


def test_other_workers_see_nothing_of_my_steps(login_client, site, bureau, technicien_b):
    make.step(site, bureau, start=MONDAY, team=[])
    page = login_client(technicien_b).get(reverse("home")).content.decode()
    assert "ws-job" not in page and _tiles(page)["Chantier"] == "0"


def test_a_started_step_that_continues_is_also_coming_with_its_dates(
    field, site, bureau, technicien
):
    """Recette R30-1, R30-2 (D-632) : « À venir » garde le chantier déjà commencé qui continue,
    à son prochain jour, et chaque étape y écrit ses dates (« 15.12 – 16.12 »), comme
    « Aujourd'hui » ; même liste au sous-traitant (``site_lists``)."""
    set_hours()
    make.step(
        site,
        bureau,
        label="Dépose",
        start=MONDAY - timedelta(days=7),
        end=WEDNESDAY,
        team=[technicien],
    )
    make.step(
        site,
        bureau,
        label="Pose",
        start=NEXT_MONDAY,
        end=NEXT_MONDAY + timedelta(2),
        team=[technicien],
    )
    for lists in (
        planning.worker_lists(technicien, today=MONDAY),
        planning.site_lists(technicien, today=MONDAY),
    ):
        assert [card.span.step for card in lists.sites_today] == ["Dépose"]
        assert [(card.span.step, card.day) for card in lists.coming] == [
            ("Dépose", TUESDAY),
            ("Pose", NEXT_MONDAY),
        ]
    coming = field.get(reverse("home"), {"vue": "a-venir"}).content.decode()
    assert "15.12 – 16.12" in coming and "21.12 – 23.12" in coming
