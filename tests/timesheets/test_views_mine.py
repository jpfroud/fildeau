"""« Mes heures » (lot F6, T013 ; FR-008, FR-009, FR-021, FR-036, contracts/routes.md).

Semaine du critère SC-001 (lundi 21.12.2026), vue le 29.12.2026 à 08:00 (``clock``).
"""

import html
from datetime import date, timedelta

import pytest

from apps.staff.models import WorkSchedule
from apps.timesheets.models import Overtime
from tests.timesheets.conftest import OFFICE_ONLY, WEEK, at, entered, fictitious_week

pytestmark = pytest.mark.django_db

URL = "/profil/heures/"


def _page(response) -> str:
    return html.unescape(response.content.decode())


def test_my_week_shows_each_day_its_items_and_the_totals(clock, worker, bureau, login_client):
    job = fictitious_week(worker, bureau)
    response = login_client(worker).get(URL, {"semaine": "2026-12-23"})
    assert response.status_code == 200
    week = response.context["week"]
    assert week.monday == WEEK
    assert [day.count.total for day in week.days] == [480, 480, 660, 0, 0, 0, 0]
    page = _page(response)
    assert "Semaine du </span>21 au 27 décembre 2026" in page
    assert '<span class="ts-cell-day" aria-hidden="true">Lun</span>' in page  # B-F12 (D-393)
    for text in ("Travail", "Congé", "Férié · Noël", "Non travaillé", "Journée de base : 8 h"):
        assert text in page
    assert job.number in page and "10:00–11:30" in page and "20:00–23:00" in page
    assert "Dont 3 h hors des heures de travail" in page
    assert "Total de la semaine" in page and "<dd>27 h</dd>" in page
    assert "<dt>Heures supplémentaires</dt>" in page and "<dd>3 h</dd>" in page
    assert "À valider" in page
    assert "?semaine=2026-12-14" in page and "?semaine=2026-12-28" in page


def test_the_grid_has_seven_short_cells_with_their_full_name(clock, worker, bureau, login_client):
    fictitious_week(worker, bureau)
    page = _page(login_client(worker).get(URL, {"semaine": "2026-12-21"}))
    assert page.count('<a class="ts-cell') == 7
    assert '<span class="visually-hidden">jeudi 24.12.2026 : </span>' in page
    assert '<span class="ts-cell-value">Congé</span>' in page
    assert '<span class="ts-cell-value">Férié</span>' in page


def test_the_month_card_counts_the_current_month(clock, worker, bureau, login_client):
    """Décembre 2026 jusqu'au mardi 29 à 08:00 : 18 jours de 8 h, la semaine du critère (27 h),
    le lundi 28 et 30 min du mardi : 147 h 30, dont 3 h en plus."""
    fictitious_week(worker, bureau)
    page = _page(login_client(worker).get(URL, {"semaine": "2026-12-21"}))
    assert "Heures – décembre 2026" in page
    assert "<dd>147 h 30</dd>" in page
    assert '<dd class="ts-plus">+ 3 h</dd>' in page


def test_the_current_week_is_shown_by_default_and_today_is_marked(clock, worker, login_client):
    response = login_client(worker).get(URL)
    week = response.context["week"]
    assert week.monday == date(2026, 12, 28)
    assert week.state.label == "En cours"
    today = week.days[1]
    assert today.today and today.count.base == 30
    assert all(day.future for day in week.days[2:])
    assert 'aria-current="date"' in response.content.decode()


def test_an_invalid_week_falls_back_to_the_current_week(clock, worker, login_client):
    client = login_client(worker)
    for value in ("hier", "2026-13-01", "1999-12-27", "3000-01-01"):
        assert client.get(URL, {"semaine": value}).context["week"].monday == date(2026, 12, 28)


def test_overtime_shows_who_noted_it(clock, worker, bureau, login_client):
    Overtime.objects.create(
        worker=worker, day=WEEK, minutes=90, entered_by=bureau, note="Pose du soir"
    )
    page = _page(login_client(worker).get(URL, {"semaine": "2026-12-21"}))
    assert "Heures supplémentaires 1 h 30, notées par Basile Bureau : Pose du soir" in page


def test_my_working_days(clock, worker, direction, login_client):
    client = login_client(worker)
    page = _page(client.get(URL))
    assert "Temps plein" in page
    assert 'Samedi</span> <span class="ts-schedule-text">ne travaille pas' in page
    WorkSchedule.objects.create(
        employee=worker,
        valid_from=date(2026, 12, 1),
        created_by=direction,
        friday_morning=False,
        friday_afternoon=False,
        wednesday_afternoon=False,
    )
    page = _page(client.get(URL))
    assert "Depuis le 01.12.2026." in page
    assert 'Mercredi</span> <span class="ts-schedule-text">matin<' in page
    assert 'Vendredi</span> <span class="ts-schedule-text">ne travaille pas' in page


def test_notices_without_company_hours_or_canton(clock, technicien, login_client):
    entered(technicien)
    page = _page(login_client(technicien).get(URL))
    assert "Horaires de l'entreprise non saisis" in page
    assert "Canton non choisi" in page


def test_a_validated_week_says_when_and_by_whom(clock, worker, bureau, direction, login_client):
    from apps.timesheets import days, rules
    from apps.timesheets.models import WeekValidation

    fictitious_week(worker, bureau)
    live = days.read([worker], WEEK, WEEK + timedelta(days=6), now=at(WEEK + timedelta(days=8)))
    WeekValidation.objects.create(
        worker=worker,
        monday=WEEK,
        validated_by=direction,
        validated_at=at(WEEK + timedelta(days=7), 9, 15),
        snapshot=rules.snapshot(live.week(worker.pk, WEEK), hours_set=True, holidays_known=True),
    )
    page = _page(login_client(worker).get(URL, {"semaine": "2026-12-21"}))
    assert "Validée le 28.12.2026 à 09:15 par Dana Direction" in page


def test_nothing_reserved_to_the_office(clock, worker, bureau, login_client):
    fictitious_week(worker, bureau)
    page = _page(login_client(worker).get(URL, {"semaine": "2026-12-21"}))
    for word in OFFICE_ONLY:
        assert word not in page


def test_only_people_who_work_in_the_field(clock, worker, bureau, direction, client, login_client):
    assert login_client(bureau).get(URL).status_code == 403
    assert login_client(direction).get(URL).status_code == 403
    anonymous = client.get(URL)
    assert anonymous.status_code == 302 and "/connexion/" in anonymous["Location"]
    direction.is_field_worker = True
    direction.save(update_fields=["is_field_worker"])
    assert login_client(direction).get(URL).status_code == 200


def test_the_profile_links_to_my_hours_for_field_workers(clock, worker, bureau, login_client):
    assert 'href="/profil/heures/"' in _page(login_client(worker).get("/profil/"))
    assert 'href="/profil/heures/"' not in _page(login_client(bureau).get("/profil/"))
