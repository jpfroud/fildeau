"""« Mes heures » (lot F6, T013 ; FR-008, FR-009, FR-021, FR-036, contracts/routes.md).

Semaine du critère SC-001 (lundi 21.12.2026), vue le 29.12.2026 à 08:00 (``clock``).
"""

import html
from datetime import date, timedelta

import pytest
from django.urls import reverse

from apps.interventions.models import Assignment
from apps.staff.models import WorkSchedule
from apps.timesheets.models import Overtime
from tests import factories, pages
from tests.timesheets.conftest import OFFICE_ONLY, WEEK, at, entered, fictitious_week

pytestmark = pytest.mark.django_db

URL = "/profil/heures/"


def _page(response) -> str:
    return pages.as_read(html.unescape(response.content.decode()).replace("\xa0", " "))


def test_my_week_shows_each_day_its_items_and_the_totals(clock, worker, bureau, login_client):
    job = fictitious_week(worker, bureau)
    response = login_client(worker).get(URL, {"semaine": "2026-12-23"})
    assert response.status_code == 200
    week = response.context["week"]
    assert week.monday == WEEK
    assert [day.count.total for day in week.days] == [480, 480, 660, 0, 0, 0, 0]
    page = _page(response)
    assert "Semaine du </span>21 au 27 décembre 2026" in page
    for text in ("Lundi 21.12", "Travail", "Congé", "Férié · Noël", "Non travaillé"):
        assert text in page
    assert job.number in page and "10:00–11:30" in page and "20:00–23:00" in page
    assert "Dont 3 h hors des heures de travail" in page
    total = page[page.index("Total de la semaine") :]
    assert '<span class="ts-label" aria-hidden="true">Base </span>24 h</td>' in total
    assert 'ts-day-extra ts-plus">+ 3 h<' in total
    assert 'ts-day-total">27 h</td>' in total
    assert "À valider" in page
    assert "?semaine=2026-12-14" in page and "?semaine=2026-12-28" in page


def test_each_intervention_shows_its_work_and_who_validates_my_week(
    clock, worker, bureau, login_client
):
    """Liste t1 n° 23 (T-A18) : le travail à côté du numéro ; « Mes heures » dit qui valide, la
    fiche du bureau garde « À valider »."""
    job = fictitious_week(worker, bureau)
    page = _page(login_client(worker).get(URL, {"semaine": "2026-12-23"}))
    assert f'<span class="ts-item-work">{job.title}</span> · <span class="ts-item-text">' in page
    assert "À valider par la Direction" in page
    office = _page(login_client(bureau).get(f"/heures/{worker.pk}/", {"semaine": "2026-12-23"}))
    assert f'<span class="ts-item-work">{job.title}</span>' in office
    assert "À valider" in office and "par la Direction" not in office


def test_the_week_is_one_table_of_seven_days(clock, worker, bureau, login_client):
    """E-G9, D-425 : la semaine ne se lit qu'une fois, dans un tableau à en-têtes (FR-037) ; un
    jour sans heure porte « — », et « Demander une correction » suit chaque jour passé."""
    fictitious_week(worker, bureau)
    page = _page(login_client(worker).get(URL, {"semaine": "2026-12-21"}))
    table = page[page.index('<table class="ts-days ts-days--ask"') : page.index("</table>")]
    for header in ("Jour", "Nature", "Interventions", "Total"):
        assert f">{header}</th>" in table
    # Un mot court sur tablette, le nom entier pour un lecteur d'écran (TAB-G5, D-615).
    for full, short in (("Journée de base", "Base"), ("Heures supplémentaires", "Suppl.")):
        assert f'<span class="ts-head-full">{full}</span>' in table
        assert f'<span class="ts-head-short" aria-hidden="true">{short}</span></th>' in table
    assert table.count('<tr id="j-') == 7
    assert '<th scope="row" role="rowheader" class="ts-day-name">Jeudi 24.12</th>' in table
    assert table.count('ts-day-total">—</td>') == 4
    assert table.count("Demander une correction<span") == 7
    assert 'href="/profil/heures/correction/?jour=2026-12-24"' in table
    assert "ts-cell" not in page


def test_an_intervention_leads_to_my_own_sheet_while_i_can_see_it(
    clock, worker, worker_b, bureau, login_client
):
    """E-G3, D-425 : le numéro mène à sa fiche de terrain, jamais à une page du bureau ; il
    devient un simple texte quand l'intervention passe à quelqu'un d'autre."""
    job = fictitious_week(worker, bureau)
    factories.force_status(job, "terminee")
    mine = Assignment.objects.create(intervention=job, worker=worker, assigned_by=bureau)
    client = login_client(worker)
    page = _page(client.get(URL, {"semaine": "2026-12-21"}))
    sheet = reverse("field:detail", args=[job.number])
    assert f'<a class="ts-item-number" href="{sheet}">' in page
    assert f"/interventions/{job.number}/" not in page
    assert client.get(sheet).status_code == 200
    mine.worker = worker_b
    mine.save(update_fields=["worker"])
    page = _page(client.get(URL, {"semaine": "2026-12-21"}))
    assert f'<span class="ts-item-number">{job.number}</span>' in page
    assert sheet not in page


def test_the_month_card_counts_the_current_month(clock, worker, bureau, login_client):
    """Décembre 2026 jusqu'au mardi 29 à 08:00 : 18 jours de 8 h, la semaine du critère (27 h),
    le lundi 28 et 30 min du mardi : 147 h 30, dont 3 h en plus."""
    fictitious_week(worker, bureau)
    page = _page(login_client(worker).get(URL, {"semaine": "2026-12-21"}))
    assert "Heures – décembre 2026" in page
    assert "<dd>147 h 30</dd>" in page
    assert '<dd class="ts-plus">+ 3 h</dd>' in page


def test_my_month_follows_the_week_i_read(clock, worker, login_client):
    """Recette R44-6 (D-653) : le 08.01.2027, ma semaine du 14 au 20 décembre montre décembre ; la
    semaine en cours, janvier."""
    clock(at(date(2027, 1, 8), 10))
    client = login_client(worker)
    assert "Heures – décembre 2026" in _page(client.get(URL, {"semaine": "2026-12-14"}))
    assert "Heures – janvier 2027" in _page(client.get(URL))


def test_i_can_read_my_other_months(clock, worker, bureau, login_client):
    """R-86 (D-546) : les mêmes flèches que la fiche du bureau, sur mes seules heures, et sans
    l'export, qui reste au bureau (FR-033)."""
    client = login_client(worker)
    page = _page(client.get(URL, {"semaine": "2026-12-21"}))
    assert f'href="{URL}?semaine=2026-12-21&mois=2026-11#mois"' in page
    response = client.get(URL, {"semaine": "2026-12-21", "mois": "2026-11"})
    page = _page(response)
    assert "Heures – novembre 2026" in page and "Heures – décembre 2026" not in page
    assert response.context["week"].monday == date(2026, 12, 21)
    assert f'href="{URL}?semaine=2026-12-21&mois=2026-10#mois"' in page
    assert f'href="{URL}?semaine=2026-12-21&mois=2026-12#mois"' in page
    assert "Exporter" not in page and "mois.xlsx" not in page and "mois.csv" not in page
    for value in ("abc", "2026-13", "1999-12", "3000-01", ""):
        assert "Heures – décembre 2026" in _page(client.get(URL, {"mois": value}))


def test_the_current_week_is_shown_by_default_and_today_is_marked(clock, worker, login_client):
    response = login_client(worker).get(URL)
    week = response.context["week"]
    assert week.monday == date(2026, 12, 28)
    assert week.state.label == "En cours"
    today = week.days[1]
    assert today.today and today.count.base == 30
    assert all(day.future for day in week.days[2:])
    page = _page(response)
    assert page.count('aria-current="date"') == 1
    assert page.count("Demander une correction<span") == 2  # lundi et aujourd'hui, pas après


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


def test_my_week_before_my_entry_is_not_to_validate(clock, worker, login_client):
    """D-611 : la même pastille grise que sur les pages du bureau."""
    entered(worker, WEEK + timedelta(days=7))
    page = _page(login_client(worker).get(URL, {"semaine": "2026-12-21"}))
    assert '<span class="status status--off">Avant l\'entrée</span>' in page
    assert "À valider" not in page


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
