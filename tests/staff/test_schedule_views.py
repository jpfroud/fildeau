"""Page « Jours de travail » (lot F6, spec 015, US6, FR-030, D-268, contracts/routes.md).

La Direction seulement (le Bureau : 403 en GET et en POST) ; une même date se met à jour, une
autre date crée une ligne ; l'historique reste ; journal ``work_schedule.set`` avec l'ancien et
le nouveau résumé. Données fictives seulement.
"""

import html
from datetime import date, time

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from apps.core.models import AuditEntry, WorkingDay
from apps.staff import schedules
from apps.staff.models import HALF_DAY_FIELDS, WorkSchedule

pytestmark = pytest.mark.django_db

START = date(2027, 1, 4)  # un lundi


def _page(response) -> str:
    assert response.status_code == 200, response.status_code
    return html.unescape(response.content.decode())


def _monday_to_thursday() -> dict[str, str]:
    """Les cases cochées du lundi au jeudi (journées entières)."""
    return {
        name: "on"
        for name in HALF_DAY_FIELDS
        if name.startswith(("monday", "tuesday", "wednesday", "thursday"))
    }


def _post(client, person, valid_from=START, **checked):
    data = {"valid_from": valid_from.isoformat(), **(checked or _monday_to_thursday())}
    return client.post(reverse("staff:schedule", args=[person.pk]), data)


def test_the_direction_sets_the_work_days_from_a_date(login_client, direction, technicien):
    client = login_client(direction)
    url = reverse("staff:schedule", args=[technicien.pk])
    page = _page(client.get(url))
    assert "Jours de travail" in page
    assert page.count('type="checkbox"') == 14
    assert page.count(" checked") == 14  # temps plein sans réglage
    response = _post(client, technicien)
    assert response.url == url
    row = WorkSchedule.objects.get()
    assert (row.employee, row.valid_from, row.created_by) == (technicien, START, direction)
    assert row.thursday_afternoon and not row.friday_morning and not row.sunday_afternoon
    page = _page(client.get(url))
    assert "Jours de travail enregistrés à partir du 04.01.2027." in page
    assert "À partir du 04.01.2027" in page
    assert "Lun, mar, mer, jeu" in page
    entry = AuditEntry.objects.get(action="work_schedule.set")
    assert (entry.object_type, entry.object_id, entry.field) == (
        "work_schedule",
        str(row.pk),
        "half_days",
    )
    assert entry.old_value == "toutes les demi-journées"
    assert entry.new_value == "lun, mar, mer, jeu, à partir du 04.01.2027"


def test_the_same_date_is_updated_and_the_history_kept(login_client, direction, technicien):
    client = login_client(direction)
    weekdays = {name: "on" for name in HALF_DAY_FIELDS if not name.startswith(("sat", "sun"))}
    _post(client, technicien, date(2026, 12, 7), **weekdays)
    _post(client, technicien)
    first = WorkSchedule.objects.get(valid_from=START)
    checked = {**_monday_to_thursday(), "friday_morning": "on"}
    response = _post(client, technicien, **checked)
    assert response.status_code == 302
    assert WorkSchedule.objects.count() == 2
    first.refresh_from_db()
    assert first.friday_morning and not first.friday_afternoon
    assert (first.updated_by, first.updated_at is not None) == (direction, True)
    last = AuditEntry.objects.filter(action="work_schedule.set").order_by("-pk").first()
    assert last.old_value == "lun, mar, mer, jeu, à partir du 04.01.2027"
    assert last.new_value == "lun, mar, mer, jeu, ven matin, à partir du 04.01.2027"
    page = _page(client.get(reverse("staff:schedule", args=[technicien.pk])))
    assert page.index("À partir du 04.01.2027") < page.index("À partir du 07.12.2026")
    assert "modifié par Dana Direction" in page


def test_nothing_changes_without_a_difference(login_client, direction, technicien):
    client = login_client(direction)
    every = dict.fromkeys(HALF_DAY_FIELDS, "on")
    response = _post(client, technicien, **every)
    assert response.status_code == 302
    assert not WorkSchedule.objects.exists()
    _post(client, technicien)
    _post(client, technicien)
    assert WorkSchedule.objects.count() == 1
    assert AuditEntry.objects.filter(action="work_schedule.set").count() == 1
    page = _page(client.get(response.url))
    assert "Aucune modification." in page


def test_a_wrong_date_is_refused(login_client, direction, technicien):
    client = login_client(direction)
    response = _post(client, technicien, date(1999, 1, 4))
    assert response.status_code == 200
    assert not WorkSchedule.objects.exists()


def test_the_office_and_the_field_are_refused(login_client, bureau, technicien):
    url = reverse("staff:schedule", args=[technicien.pk])
    for user in (bureau, technicien):
        client = login_client(user)
        assert client.get(url).status_code == 403
        assert _post(client, technicien).status_code == 403
    assert not WorkSchedule.objects.exists()


def test_the_service_refuses_anyone_but_the_direction(bureau, technicien):
    with pytest.raises(PermissionDenied):
        schedules.save_schedule(
            technicien, valid_from=START, values={"monday_morning": True}, actor=bureau
        )


def test_links_for_the_direction_only(login_client, direction, bureau, technicien):
    url = reverse("staff:schedule", args=[technicien.pk])
    detail = reverse("staff:detail", args=[technicien.pk])
    assert f'href="{url}"' in _page(login_client(direction).get(detail))
    assert url not in _page(login_client(bureau).get(detail))


def test_summary_texts():
    every = dict.fromkeys(HALF_DAY_FIELDS, True)
    assert schedules.summary(every) == "toutes les demi-journées"
    assert schedules.summary(dict.fromkeys(HALF_DAY_FIELDS, False)) == "aucune demi-journée"
    afternoon = {**dict.fromkeys(HALF_DAY_FIELDS, False), "saturday_afternoon": True}
    assert schedules.summary(afternoon, START) == "sam après-midi, à partir du 04.01.2027"


def test_closed_half_days_read_closed_and_keep_their_value(login_client, direction, technicien):
    """B-G11 (D-394) : le samedi et le dimanche de l'entreprise fermée se lisent « Fermé » ; une
    case déjà cochée ce jour-là garde sa valeur (champ caché), sans effet tant que c'est fermé."""
    for weekday in range(7):
        opened = weekday < 5
        WorkingDay.objects.create(
            weekday=weekday,
            morning_start=time(7, 30) if opened else None,
            morning_end=time(12) if opened else None,
            afternoon_start=time(13) if opened else None,
            afternoon_end=time(17) if opened else None,
        )
    client = login_client(direction)
    _post(client, technicien, **_monday_to_thursday(), saturday_morning="on")
    page = _page(client.get(reverse("staff:schedule", args=[technicien.pk])))
    assert page.count('class="ts-half-closed"') == 4
    assert '<input type="hidden" name="saturday_morning" value="on">' in page
    assert 'type="checkbox" name="saturday_morning"' not in page
    assert 'type="checkbox" name="friday_afternoon"' in page
    assert "ne compte que si" not in page
    # R-80 (D-548) : « Fermé » se comprend seul, la page ne l'explique plus.
    assert "la page écrit" not in page
