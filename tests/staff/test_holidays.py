"""Jours fériés des cantons et fermetures (FR-013 à FR-015, research.md R1 et R2)."""

from datetime import date

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.staff import holidays
from apps.staff.models import Closure

# Dimanche de Pâques (calendrier grégorien), référence publiée pour 2026 à 2035 (R2).
EASTER = {
    2026: date(2026, 4, 5),
    2027: date(2027, 3, 28),
    2028: date(2028, 4, 16),
    2029: date(2029, 4, 1),
    2030: date(2030, 4, 21),
    2031: date(2031, 4, 13),
    2032: date(2032, 3, 28),
    2033: date(2033, 4, 17),
    2034: date(2034, 4, 9),
    2035: date(2035, 3, 25),
}

# Jours fériés officiels de Genève (loi genevoise), publiés par l'État pour 2026 et 2027.
GENEVA = {
    2026: [
        date(2026, 1, 1),
        date(2026, 4, 3),
        date(2026, 4, 6),
        date(2026, 5, 14),
        date(2026, 5, 25),
        date(2026, 8, 1),
        date(2026, 9, 10),
        date(2026, 12, 25),
        date(2026, 12, 31),
    ],
    2027: [
        date(2027, 1, 1),
        date(2027, 3, 26),
        date(2027, 3, 29),
        date(2027, 5, 6),
        date(2027, 5, 17),
        date(2027, 8, 1),
        date(2027, 9, 9),
        date(2027, 12, 25),
        date(2027, 12, 31),
    ],
}

SWISS_CANTONS = {
    "AG",
    "AI",
    "AR",
    "BE",
    "BL",
    "BS",
    "FR",
    "GE",
    "GL",
    "GR",
    "JU",
    "LU",
    "NE",
    "NW",
    "OW",
    "SG",
    "SH",
    "SO",
    "SZ",
    "TG",
    "TI",
    "UR",
    "VD",
    "VS",
    "ZG",
    "ZH",
}


@pytest.mark.parametrize(("year", "sunday"), sorted(EASTER.items()))
def test_easter_matches_the_published_dates(year, sunday):
    assert holidays.easter(year) == sunday
    assert sunday.weekday() == 6


@pytest.mark.parametrize("year", sorted(GENEVA))
def test_geneva_holidays_match_the_official_list(year):
    assert [day for day, _ in holidays.year_list("GE", year)] == GENEVA[year]


def test_geneva_names_are_plain_french():
    names = {day: holiday.name for day, holiday in holidays.year_list("GE", 2026)}
    assert names[date(2026, 5, 14)] == "Ascension"
    assert names[date(2026, 9, 10)] == "Jeûne genevois"
    assert names[date(2026, 12, 31)] == "Restauration de la République"


def test_every_canton_is_listed_with_known_holidays():
    assert set(holidays.CANTONS) == SWISS_CANTONS
    for code, (name, holiday_codes) in holidays.CANTONS.items():
        assert name, code
        assert holiday_codes, code
        assert set(holiday_codes) <= set(holidays.CATALOG), code
        assert "national_day" in holiday_codes, code
        assert len(holiday_codes) == len(set(holiday_codes)), code
    names = [name for _, name in holidays.CANTON_CHOICES]
    assert names == sorted(names) and len(names) == 26


def test_moving_rules_of_other_cantons():
    vaud = {holiday.code: day for day, holiday in holidays.year_list("VD", 2026)}
    assert vaud["lundi_jeune"] == date(2026, 9, 21)  # lundi après le 3e dimanche de septembre
    glarus = {holiday.code: day for day, holiday in holidays.year_list("GL", 2026)}
    # Premier jeudi d'avril, sauf le Jeudi saint (2 avril 2026) : une semaine plus tard.
    assert glarus["naefelser_fahrt"] == date(2026, 4, 9)
    glarus_2027 = {h.code: day for day, h in holidays.year_list("GL", 2027)}
    assert glarus_2027["naefelser_fahrt"] == date(2027, 4, 1)


def test_neuchatel_adds_the_next_day_only_when_the_holiday_is_a_sunday():
    def codes(year):
        return {holiday.code: day for day, holiday in holidays.year_list("NE", year)}

    assert codes(2033)["ne_dec_26"] == date(2033, 12, 26)  # Noël 2033 : un dimanche
    assert "ne_dec_26" not in codes(2026)
    assert codes(2034)["ne_jan_2"] == date(2034, 1, 2)  # 1er janvier 2034 : un dimanche
    assert "ne_jan_2" not in codes(2027)


@pytest.mark.django_db
def test_nothing_is_closed_until_the_canton_is_chosen(direction):
    found = holidays.closed_days(date(2026, 1, 1), date(2026, 12, 31))
    assert found.days == {} and found.known is False


@pytest.mark.django_db
def test_closed_days_merge_holidays_and_closures(direction, geneva, django_assert_num_queries):
    holidays.add_closure(
        start_date=date(2026, 12, 24),
        end_date=date(2026, 12, 26),
        label="Fermeture de fin d'année",
        actor=direction,
    )
    with django_assert_num_queries(2):
        found = holidays.closed_days(date(2026, 12, 20), date(2027, 1, 2))
    assert found.known is True
    assert found.days == {
        date(2026, 12, 24): "Fermeture de fin d'année",
        date(2026, 12, 25): "Noël",  # le jour férié garde son nom
        date(2026, 12, 26): "Fermeture de fin d'année",
        date(2026, 12, 31): "Restauration de la République",
        date(2027, 1, 1): "Nouvel An",
    }


@pytest.mark.django_db
def test_a_worked_holiday_is_an_ordinary_day(direction, geneva):
    codes = [h.code for _, h in holidays.year_list("GE", 2026) if h.code != "restoration_ge"]
    assert holidays.save_settings(canton="GE", observed=codes, actor=direction) == "jours"
    found = holidays.closed_days(date(2026, 12, 31), date(2027, 12, 31))
    assert date(2026, 12, 31) not in found.days
    assert date(2027, 12, 31) not in found.days  # un jour décoché vaut chaque année
    assert found.days[date(2027, 1, 1)] == "Nouvel An"
    entry = AuditEntry.objects.get(action="holidays.worked")
    assert entry.new_value == "restoration_ge" and entry.actor == direction


@pytest.mark.django_db
def test_changing_canton_keeps_only_the_worked_days_both_have(direction, geneva):
    observed = [h.code for _, h in holidays.year_list("GE", 2026) if h.code != "ascension"]
    holidays.save_settings(canton="GE", observed=observed, actor=direction)
    # Les cases envoyées étaient celles de Genève : ignorées quand le canton change.
    assert holidays.save_settings(canton="VD", observed=[], actor=direction) == "canton"
    staff_settings = holidays.current_settings()
    assert staff_settings.canton == "VD"
    assert staff_settings.worked_holidays == ["ascension"]
    assert AuditEntry.objects.filter(action="holidays.canton").count() == 2
    assert holidays.save_settings(canton="VD", observed=[], actor=direction) == "jours"
    assert holidays.save_settings(canton="VD", observed=[], actor=direction) == ""


@pytest.mark.django_db
def test_the_service_keeps_a_chosen_canton(direction, geneva):
    """I-11 : même une page ouverte avant le choix du canton ne l'efface pas."""
    with pytest.raises(ValidationError, match="Choisissez un canton."):
        holidays.save_settings(canton="", observed=[], actor=direction)
    assert holidays.current_settings().canton == "GE"
    assert AuditEntry.objects.filter(action="holidays.canton").count() == 1


@pytest.mark.django_db
def test_a_holiday_absent_from_the_shown_year_keeps_its_choice(login_client, direction):
    """Neuchâtel ne connaît le lendemain du Nouvel An et de Noël que certaines années : une page
    d'une autre année, enregistrée sans rien toucher, ne les note pas « travaillés »."""
    holidays.save_settings(canton="NE", observed=[], actor=direction)
    shown = [holiday.code for _, holiday in holidays.year_list("NE", 2026)]
    assert "ne_jan_2" not in shown and "ne_dec_26" not in shown
    client = login_client(direction)
    url = f"{reverse('staff:holidays')}?annee=2026"
    page = client.post(url, {"canton": "NE", "observed": shown}, follow=True).content.decode()
    assert "Rien n&#x27;a changé." in page
    assert holidays.current_settings().worked_holidays == []
    client.post(url, {"canton": "NE", "observed": shown[1:]})
    assert holidays.current_settings().worked_holidays == [shown[0]]


@pytest.mark.django_db
def test_only_the_direction_sets_holidays_and_closures(bureau, direction):
    with pytest.raises(PermissionDenied):
        holidays.save_settings(canton="GE", observed=[], actor=bureau)
    with pytest.raises(PermissionDenied):
        holidays.add_closure(
            start_date=date(2026, 8, 3), end_date=date(2026, 8, 7), label="Été", actor=bureau
        )
    with pytest.raises(ValueError):
        holidays.save_settings(canton="XX", observed=[], actor=direction)
    assert holidays.current_settings().canton == ""


@pytest.mark.django_db
def test_a_closure_needs_ordered_dates_and_a_label(direction):
    with pytest.raises(ValidationError):
        holidays.add_closure(
            start_date=date(2026, 8, 7), end_date=date(2026, 8, 3), label="Été", actor=direction
        )
    with pytest.raises(ValidationError):
        holidays.add_closure(
            start_date=date(2026, 8, 3), end_date=date(2026, 8, 7), label="", actor=direction
        )
    assert not Closure.objects.exists()


@pytest.mark.django_db
def test_removing_a_closure_is_journaled_once(direction):
    closure = holidays.add_closure(
        start_date=date(2026, 8, 3), end_date=date(2026, 8, 7), label="Été", actor=direction
    )
    assert holidays.remove_closure(closure.pk, actor=direction) is True
    assert holidays.remove_closure(closure.pk, actor=direction) is False
    entry = AuditEntry.objects.get(action="closure.remove")
    assert entry.old_value == "2026-08-03..2026-08-07 Été"
