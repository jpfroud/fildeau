"""Horaires de l'entreprise et confirmation des absences, dans « Réglages » (T024, T025).

FR-016, FR-021, R8, D-076 : réservés à la Direction ; rien de prérempli ; les sept jours
créés au premier enregistrement ; chaque modification journalisée.
"""

from datetime import time

import pytest
from django.urls import reverse

from apps.core.models import AuditEntry, SiteSettings, WorkingDay
from apps.core.working_hours import (
    NO_RANGE,
    absences_tracked,
    compact,
    company_hours,
)

pytestmark = pytest.mark.django_db

URL = "/reglages/horaires/"
PARTS = ("morning_start", "morning_end", "afternoon_start", "afternoon_end")


@pytest.fixture
def boss(login_client, direction):
    return login_client(direction)


def week(**days):
    """Formulaire vide, puis les jours donnés : ``{0: ("07:30", "12:00", "13:00", "17:00")}``."""
    data = {f"{day}-{part}": "" for day in range(7) for part in PARTS}
    for key, values in days.items():
        for part, value in zip(PARTS, values, strict=True):
            data[f"{key[1:]}-{part}"] = value
    return data


WEEKDAY = ("07:30", "12:00", "13:00", "17:00")
STANDARD = week(
    d0=WEEKDAY, d1=WEEKDAY, d2=WEEKDAY, d3=WEEKDAY, d4=WEEKDAY, d5=("08:00", "12:00", "", "")
)


def journal():
    return list(
        AuditEntry.objects.filter(action="settings.update")
        .order_by("id")
        .values_list("field", "old_value", "new_value")
    )


def test_route_name():
    assert reverse("working_hours") == URL


@pytest.mark.parametrize("role", ["bureau", "technicien"])
def test_only_direction_opens_the_hours(login_client, request, role):
    client = login_client(request.getfixturevalue(role))
    assert client.get(URL).status_code == 403
    assert client.post(URL, STANDARD | {"absences_tracked": "on"}).status_code == 403
    assert not WorkingDay.objects.exists()
    assert not absences_tracked()


def test_nothing_is_prefilled_nor_read_into_existence(boss):
    page = boss.get(URL).content.decode()
    assert page.count('type="time"') == 28
    assert 'type="time" name="0-morning_start" value=' not in page
    assert "Horaires non renseignés" in page
    assert not WorkingDay.objects.exists() and not SiteSettings.objects.exists()
    assert company_hours() == [] and absences_tracked() is False


def test_settings_page_links_to_the_hours(boss):
    assert f'href="{URL}"' in boss.get(reverse("site_settings")).content.decode()


def test_saving_creates_the_seven_days_and_journals(boss):
    response = boss.post(URL, STANDARD | {"absences_tracked": "on"})
    assert response.status_code == 302 and response.url == URL
    assert "Horaires enregistrés." in boss.get(URL).content.decode()
    days = company_hours()
    assert [day.weekday for day in days] == list(range(7))
    assert (days[0].morning_start, days[0].afternoon_end) == (time(7, 30), time(17))
    assert (days[5].morning_end, days[5].afternoon_start) == (time(12), None)
    assert (days[6].morning_start, days[6].afternoon_start) == (None, None)
    expected = (
        "lun 07:30-12:00 13:00-17:00 | mar 07:30-12:00 13:00-17:00 | "
        "mer 07:30-12:00 13:00-17:00 | jeu 07:30-12:00 13:00-17:00 | "
        "ven 07:30-12:00 13:00-17:00 | sam 08:00-12:00 | dim fermé"
    )
    assert compact(days) == expected
    assert journal() == [
        ("working_hours", "non renseignés", expected),
        ("absences_tracked", "non", "oui"),
    ]
    assert absences_tracked() is True
    page = boss.get(URL).content.decode()
    assert 'name="0-morning_start" value="07:30"' in page
    assert "Horaires non renseignés" not in page


def test_saving_the_same_values_changes_nothing(boss):
    boss.post(URL, STANDARD)
    response = boss.post(URL, STANDARD)
    assert "Aucune modification." in boss.get(response.url).content.decode()
    assert [field for field, _, _ in journal()] == ["working_hours"]


def test_changing_one_day_and_the_confirmation(boss):
    boss.post(URL, STANDARD | {"absences_tracked": "on"})
    boss.post(URL, STANDARD | {"5-morning_start": "", "5-morning_end": ""})
    assert journal()[-2][2].endswith("ven 07:30-12:00 13:00-17:00 | sam fermé | dim fermé")
    assert journal()[-1] == ("absences_tracked", "oui", "non")
    assert WorkingDay.objects.count() == 7
    assert absences_tracked() is False


BOTH_MORNING = "Indiquez le début et la fin de la plage du matin."
BOTH_AFTERNOON = "Indiquez le début et la fin de la plage de l'après-midi."
END_AFTER_START = "La fin doit suivre le début."
AFTERNOON_AFTER_MORNING = "L'après-midi commence après la fin du matin."
NOT_A_TIME = "Indiquez une heure, par exemple 07:30."


@pytest.mark.parametrize(
    ("data", "error"),
    [
        (week(d0=("07:30", "", "", "")), BOTH_MORNING),
        (week(d2=("", "", "", "17:00")), BOTH_AFTERNOON),
        (week(d0=("12:00", "07:30", "", "")), END_AFTER_START),
        (week(d0=("07:30", "07:30", "", "")), END_AFTER_START),
        (week(d0=("07:30", "12:00", "11:00", "17:00")), AFTERNOON_AFTER_MORNING),
        (week(d0=("25:00", "12:00", "", "")), NOT_A_TIME),
        (week(), NO_RANGE),
    ],
)
def test_wrong_hours_save_nothing(boss, data, error):
    response = boss.post(URL, data)
    assert response.status_code == 200
    assert error.replace("'", "&#x27;") in response.content.decode()
    assert not WorkingDay.objects.exists()
    assert journal() == []


def test_one_wrong_day_saves_none_of_the_others(boss):
    response = boss.post(URL, STANDARD | {"6-afternoon_start": "14:00"})
    assert response.status_code == 200
    assert not WorkingDay.objects.exists()


def test_a_continuous_day_is_admitted(boss):
    boss.post(URL, week(d0=("07:00", "12:00", "12:00", "16:00")))
    assert compact(company_hours()).startswith("lun 07:00-12:00 12:00-16:00 | mar fermé")
