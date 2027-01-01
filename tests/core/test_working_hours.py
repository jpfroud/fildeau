"""Horaires de l'entreprise et confirmation des absences, dans « Réglages » (T024, T025, T033).

FR-016, FR-021, R8, D-076 : réservés à la Direction ; rien de prérempli ; jours ouverts cochés
et horaires habituels saisis une seule fois, autres horaires pour un jour donné (retour de JP du
14.12.2026) ; les sept jours créés au premier enregistrement ; chaque modification journalisée.
"""

import re
from datetime import date, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AuditEntry, SiteSettings, WorkingDay
from apps.core.working_hours import (
    AFTERNOON_AFTER_MORNING,
    CLOSED_DAY,
    END_AFTER_START,
    NO_DAY,
    NO_USUAL,
    absences_tracked,
    compact,
    company_hours,
    hours_since,
    initial_values,
    total_text,
)

pytestmark = pytest.mark.django_db

URL = "/reglages/horaires/"
PARTS = ("morning_start", "morning_end", "afternoon_start", "afternoon_end")
EMPTY = ("", "", "", "")
WEEKDAY = ("07:30", "12:00", "13:00", "17:00")
SATURDAY = ("08:00", "12:00", "", "")


@pytest.fixture
def boss(login_client, direction):
    return login_client(direction)


def week(days=(), usual=EMPTY, **others):
    """Le formulaire : jours ouverts, horaires habituels, puis d'autres horaires pour un jour,
    par exemple ``week(range(6), WEEKDAY, d5=SATURDAY)``."""
    data = {"days": [str(day) for day in days]} | dict(zip(PARTS, usual, strict=True))
    data |= {f"{day}-{part}": "" for day in range(7) for part in PARTS}
    for key, values in others.items():
        data |= {f"{key[1:]}-{part}": value for part, value in zip(PARTS, values, strict=True)}
    return data


STANDARD = week(range(6), WEEKDAY, d5=SATURDAY)
STANDARD_COMPACT = (
    "lun 07:30-12:00 13:00-17:00 | mar 07:30-12:00 13:00-17:00 | "
    "mer 07:30-12:00 13:00-17:00 | jeu 07:30-12:00 13:00-17:00 | "
    "ven 07:30-12:00 13:00-17:00 | sam 08:00-12:00 | dim fermé"
)


def journal():
    return list(
        AuditEntry.objects.filter(action="settings.update")
        .order_by("id")
        .values_list("field", "old_value", "new_value")
    )


def checked_days(page: str) -> list[str]:
    return re.findall(r'<input type="checkbox" name="days" value="(\d)"[^>]* checked', page)


def as_posted(initial: dict) -> dict:
    """La page telle qu'elle s'affiche, renvoyée sans rien toucher."""
    data = week(initial.get("days", ()))
    for name, value in initial.items():
        if isinstance(value, time):
            data[name] = f"{value:%H:%M}"
    if initial["absences_tracked"]:
        data["absences_tracked"] = "on"
    if initial.get("hours_since"):
        data["hours_since"] = f"{initial['hours_since']:%Y-%m-%d}"
    return data


def day_states(page) -> list[str]:
    """Le texte à droite de chaque jour de « Jours aux horaires différents » ; la ligne qui déplie
    les pages de « Paramètres » (D-406) n'en est pas une."""
    summaries = re.findall(r'<summary class="i-chevron-right">(.*?)</summary>', page)
    return [(re.findall(r'class="hours">(.*?)</span>', text) or [""])[0] for text in summaries]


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
    assert page.count('type="checkbox" name="days"') == 7
    assert checked_days(page) == []
    # Quatre heures habituelles, puis quatre par jour, repliées.
    assert page.count('type="time"') == 4 + 28
    assert re.search(r'type="time" name="[\w-]+" value=', page) is None
    assert page.count("<details>") == 7 and "<details open>" not in page
    assert day_states(page) == [""] * 7  # ni « Fermé » ni « habituels » tant que rien n'est choisi
    assert "Horaires non renseignés" in page
    assert not WorkingDay.objects.exists() and not SiteSettings.objects.exists()
    assert company_hours() == [] and absences_tracked() is False


def test_settings_page_links_to_the_hours(boss):
    assert f'href="{URL}"' in boss.get(reverse("site_settings")).content.decode()


def test_saving_creates_the_seven_days_and_journals(boss):
    response = boss.post(URL, STANDARD | {"absences_tracked": "on"})
    assert response.status_code == 302 and response.url == URL
    assert "Horaires enregistrés" in boss.get(URL).content.decode()
    days = company_hours()
    assert [day.weekday for day in days] == list(range(7))
    assert (days[0].morning_start, days[0].afternoon_end) == (time(7, 30), time(17))
    assert (days[5].morning_end, days[5].afternoon_start) == (time(12), None)
    assert (days[6].morning_start, days[6].afternoon_start) == (None, None)
    assert compact(days) == STANDARD_COMPACT
    assert journal() == [
        ("working_hours", "non renseignés", STANDARD_COMPACT),
        ("absences_tracked", "non", "oui"),
    ]
    assert absences_tracked() is True
    # La page relue : les jours ouverts cochés, les horaires habituels une fois, le samedi
    # déplié avec ses propres horaires ; les autres jours repliés et vides.
    page = boss.get(URL).content.decode()
    assert checked_days(page) == ["0", "1", "2", "3", "4", "5"]
    assert 'name="morning_start" value="07:30"' in page
    assert 'name="afternoon_end" value="17:00"' in page
    assert 'name="5-morning_start" value="08:00"' in page
    # À droite de chaque jour, ce qu'il suit (E-F5, D-428).
    assert day_states(page) == ["Horaires habituels"] * 5 + ["08:00–12:00", "Fermé"]
    assert page.count("<details open>") == 1
    assert 'name="0-morning_start" value=' not in page
    assert "Horaires non renseignés" not in page


def test_the_page_and_the_message_say_how_many_hours_it_makes(boss):
    """Recette R57-2 (D-714) : une faute de frappe se voit au total, avant qu'elle change les
    heures de tout le monde."""
    assert "par semaine" not in boss.get(URL).content.decode()  # rien d'enregistré : rien à dire
    boss.post(URL, STANDARD)
    page = boss.get(URL).content.decode().replace("\u00a0", " ")
    assert "Horaires enregistrés : 8 h 30 par jour, 46 h 30 par semaine." in page
    page = boss.get(URL).content.decode().replace("\u00a0", " ")
    assert "Horaires enregistrés" not in page
    assert '<p class="hours-base">8 h 30 par jour, 46 h 30 par semaine</p>' in page
    # Une page refusée ne montre pas le total enregistré à côté d'une autre saisie.
    refused = boss.post(URL, week((0,), ("07:30", "", "", ""))).content.decode()
    assert "hours-base" not in refused


@pytest.mark.parametrize(
    ("data", "text"),
    [
        (week(range(5), ("07:30", "12:00", "13:00", "16:30")), "8 h par jour, 40 h par semaine"),
        (
            week(range(6), ("08:00", "12:00", "13:00", "17:00"), d5=("08:00", "09:00", "", "")),
            "8 h par jour, 41 h par semaine",
        ),
        # Seulement des jours aux horaires propres : le plus fréquent, sinon le premier.
        (week((5, 6), d5=SATURDAY, d6=("09:00", "11:00", "", "")), "4 h par jour, 6 h par semaine"),
        (week((0,), ("08:00", "08:45", "", "")), "45 min par jour, 45 min par semaine"),
    ],
)
def test_the_total_of_a_week(boss, data, text):
    boss.post(URL, data)
    assert total_text(company_hours()).replace("\u00a0", " ") == text


def test_the_page_says_what_a_change_does_to_past_weeks(boss):
    """Lot L6 (D-544) : les horaires n'ont pas de date d'effet ; à la première saisie, aucune
    semaine ne se valide encore, et la phrase n'aiderait personne."""
    told = "Un changement vaut aussi pour les semaines passées pas encore validées"
    assert told not in boss.get(URL).content.decode()
    boss.post(URL, STANDARD)
    assert f"{told}&nbsp;: validez-les d'abord." in boss.get(URL).content.decode()


def test_saving_the_same_values_changes_nothing(boss):
    boss.post(URL, STANDARD)
    response = boss.post(URL, STANDARD)
    assert "Aucune modification." in boss.get(response.url).content.decode()
    assert [field for field, _, _ in journal()] == ["working_hours"]


@pytest.mark.parametrize(
    "data",
    [
        STANDARD,
        # Chaque jour ses horaires : ceux du lundi deviennent les horaires habituels.
        week(
            (0, 2, 4),
            WEEKDAY,
            d2=("08:00", "12:00", "", ""),
            d4=("", "", "13:00", "16:00"),
        ),
        # Égalité : les horaires du premier jour l'emportent.
        week(range(4), WEEKDAY, d2=SATURDAY, d3=SATURDAY),
        # Journée continue, et un jour aux horaires identiques aux habituels.
        week(
            range(5), ("07:00", "12:00", "12:00", "16:00"), d1=("07:00", "12:00", "12:00", "16:00")
        ),
        # Seulement des jours aux horaires propres, sans horaires habituels.
        week((5, 6), d5=SATURDAY, d6=("09:00", "11:00", "", "")),
    ],
)
def test_the_page_as_shown_saves_nothing_new(boss, data):
    boss.post(URL, data | {"absences_tracked": "on"})
    # « Heures suivies depuis le » : la date proposée s'enregistre une fois (recette P50-1).
    boss.post(URL, as_posted(initial_values()))
    saved = compact(company_hours())
    response = boss.post(URL, as_posted(initial_values()))
    assert response.status_code == 302
    assert "Aucune modification." in boss.get(URL).content.decode()
    assert compact(company_hours()) == saved
    fields = [field for field, _, _ in journal()]
    assert fields == ["working_hours", "absences_tracked", "hours_since"]


def test_the_most_frequent_hours_become_the_usual_ones(boss):
    boss.post(URL, week(range(5), WEEKDAY, d0=SATURDAY))
    initial = initial_values()
    assert initial["days"] == [0, 1, 2, 3, 4]
    assert (initial["morning_start"], initial["afternoon_end"]) == (time(7, 30), time(17))
    assert (initial["0-morning_start"], initial["0-afternoon_start"]) == (time(8), None)
    assert not any(key.startswith(("1-", "2-", "3-", "4-", "5-", "6-")) for key in initial)


def test_changing_one_day_and_the_confirmation(boss):
    boss.post(URL, STANDARD | {"absences_tracked": "on"})
    boss.post(URL, week(range(5), WEEKDAY))
    assert journal()[-2][2].endswith("ven 07:30-12:00 13:00-17:00 | sam fermé | dim fermé")
    assert journal()[-1] == ("absences_tracked", "oui", "non")
    assert WorkingDay.objects.count() == 7
    assert absences_tracked() is False


def test_unticking_a_day_closes_it_without_clearing_its_hours(boss):
    """Décocher le samedi suffit à le fermer : ses horaires restés affichés sont ignorés."""
    boss.post(URL, STANDARD)
    shown = as_posted(initial_values())
    assert shown["5-morning_start"] == "08:00"
    response = boss.post(URL, shown | {"days": ["0", "1", "2", "3", "4"]})
    assert response.status_code == 302
    assert compact(company_hours()).endswith("| sam fermé | dim fermé")


def test_hours_typed_for_an_unticked_day_are_refused(boss):
    """Des horaires saisis pour un jour non coché : un oubli de cocher le jour, signalé."""
    boss.post(URL, STANDARD)
    response = boss.post(
        URL, as_posted(initial_values()) | {"6-morning_start": "09:00", "6-morning_end": "11:00"}
    )
    assert response.status_code == 200
    assert CLOSED_DAY.replace("'", "&#x27;") in response.content.decode()
    assert compact(company_hours()) == STANDARD_COMPACT


def test_a_day_with_its_own_hours_needs_no_usual_hours(boss):
    boss.post(URL, week((5,), d5=SATURDAY))
    assert compact(company_hours()) == (
        "lun fermé | mar fermé | mer fermé | jeu fermé | ven fermé | sam 08:00-12:00 | dim fermé"
    )


def test_a_continuous_day_is_admitted(boss):
    boss.post(URL, week((0,), ("07:00", "12:00", "12:00", "16:00")))
    assert compact(company_hours()).startswith("lun 07:00-12:00 12:00-16:00 | mar fermé")


BOTH_MORNING = "Indiquez le début et la fin de la plage du matin."
BOTH_AFTERNOON = "Indiquez le début et la fin de la plage de l'après-midi."
NOT_A_TIME = "Indiquez une heure, par exemple 07:30."


@pytest.mark.parametrize(
    ("data", "error"),
    [
        (week((0,), ("07:30", "", "", "")), BOTH_MORNING),
        (week((0,), ("", "", "", "17:00")), BOTH_AFTERNOON),
        (week((0,), ("12:00", "07:30", "", "")), END_AFTER_START),
        (week((0,), ("07:30", "07:30", "", "")), END_AFTER_START),
        (week((0,), ("07:30", "12:00", "11:00", "17:00")), AFTERNOON_AFTER_MORNING),
        (week((0,), ("25:00", "12:00", "", "")), NOT_A_TIME),
        (week(), NO_DAY),
        (week((), WEEKDAY), NO_DAY),
        (week((0, 1)), NO_USUAL),
        (week((0, 5), d5=SATURDAY), NO_USUAL),
        (week((0,), WEEKDAY, d6=SATURDAY), CLOSED_DAY),
        (week((5,), WEEKDAY, d5=("12:00", "08:00", "", "")), END_AFTER_START),
        (week((5,), WEEKDAY, d5=("08:00", "", "", "")), BOTH_MORNING),
        (week((5,), WEEKDAY, d5=("08:00", "12:00", "11:00", "14:00")), AFTERNOON_AFTER_MORNING),
    ],
)
def test_wrong_hours_save_nothing(boss, data, error):
    response = boss.post(URL, data)
    assert response.status_code == 200
    page = response.content.decode()
    assert error.replace("'", "&#x27;") in page
    assert "Les horaires ne sont pas enregistrés" in page
    assert not WorkingDay.objects.exists()
    assert journal() == []


@pytest.mark.parametrize(
    ("data", "error", "field"),
    [
        (
            week(range(5), ("00:00", "12:00", "13:00", "23:59")),
            "22 h 59 par jour, 12 h au plus : vérifiez les heures.",
            "afternoon_end",
        ),
        (
            week(range(5), WEEKDAY, d0=("00:00", "12:00", "12:00", "23:00")),
            "23 h le lundi, 12 h au plus : vérifiez les heures.",
            "0-afternoon_end",
        ),
        (
            week(range(5), ("06:00", "18:01", "", "")),
            "12 h 01 par jour, 12 h au plus : vérifiez les heures.",
            "morning_end",
        ),
        (
            week(range(6), WEEKDAY, d5=("", "", "10:00", "23:30")),
            "13 h 30 le samedi, 12 h au plus : vérifiez les heures.",
            "5-afternoon_end",
        ),
    ],
)
def test_a_day_of_more_than_twelve_hours_is_refused(boss, data, error, field):
    """Recette R57-2 (D-714) : « 23:59 » au lieu de « 16:30 » passait sans un mot, et toutes les
    semaines pas encore validées changeaient aussitôt."""
    response = boss.post(URL, data)
    assert response.status_code == 200
    (found,) = response.context["form"].errors.values()
    assert [text.replace("\u00a0", " ") for text in found] == [error]
    assert list(response.context["form"].errors) == [field]
    assert not WorkingDay.objects.exists()


@pytest.mark.parametrize(
    "data",
    [
        week(range(5), ("06:00", "12:00", "13:00", "19:00")),  # 12 h tout juste
        week(range(5), WEEKDAY, d0=("06:00", "18:00", "", "")),
        # Des horaires habituels que personne ne suit : chaque jour ouvert a les siens.
        week((5,), ("00:00", "12:00", "13:00", "23:59"), d5=SATURDAY),
    ],
)
def test_twelve_hours_are_admitted(boss, data):
    assert boss.post(URL, data).status_code == 302


def test_hours_saved_before_the_limit_still_open_and_can_be_corrected(boss):
    """Une journée de 23 h déjà enregistrée n'empêche rien : la page s'ouvre, dit son total, et une
    correction passe."""
    for weekday in range(7):
        opened = weekday < 5
        WorkingDay.objects.create(
            weekday=weekday,
            morning_start=time(0) if opened else None,
            morning_end=time(12) if opened else None,
            afternoon_start=time(12) if opened else None,
            afternoon_end=time(23) if opened else None,
        )
    page = boss.get(URL).content.decode().replace("\u00a0", " ")
    assert "23 h par jour, 115 h par semaine" in page
    assert boss.post(URL, STANDARD).status_code == 302
    assert compact(company_hours()) == STANDARD_COMPACT


def test_the_state_of_a_day_follows_what_was_sent(boss):
    """Une page refusée montre la saisie : un jour décoché est « Fermé », un jour incomplet
    n'annonce rien, un numéro de jour inventé ne casse pas la page."""
    data = STANDARD | {"days": ["0", "2", "٣x"], "5-morning_end": "", "afternoon_end": ""}
    page = boss.post(URL, data).content.decode()
    assert "Les horaires ne sont pas enregistrés" in page
    usual, closed = "Horaires habituels", "Fermé"
    assert day_states(page) == [usual, closed, usual, closed, closed, "", closed]


def test_a_day_in_error_is_shown_open(boss):
    page = boss.post(URL, week((0,), WEEKDAY, d6=SATURDAY)).content.decode()
    assert page.count("<details open>") == 1
    assert '<summary class="i-chevron-right">Dimanche<span' in page


def test_the_error_of_the_open_days_is_under_their_title(boss):
    """Comme tout choix groupé (D-609) : le titre, son erreur juste dessous, reliée au groupe, puis
    les jours."""
    page = boss.post(URL, week()).content.decode()
    assert 'class="choices has-error" aria-describedby="days-errors"' in page
    order = ["<legend>Jours ouverts</legend>", 'id="days-errors"', 'class="day-chip"']
    found = [page.index(marker) for marker in order]
    assert found == sorted(found)


def test_the_two_hours_of_a_half_day_stay_together(boss):
    """R-84 (D-548) : une demi-journée est une paire, début et fin ; l'erreur de l'une se lit sous
    les deux, sur toute leur largeur (tests/e2e/test_phone_forms.py la mesure)."""
    page = boss.post(URL, week((0,), ("07:30", "", "", ""))).content.decode()
    pairs = page.split('<div class="hour-pair">')[1:]
    assert len(pairs) == 2 + 2 * 7  # les horaires habituels, puis chaque jour
    names = [re.findall(r'<input type="time" name="([^"]+)"', pair) for pair in pairs]
    assert names[0] == ["morning_start", "morning_end"]
    assert names[1] == ["afternoon_start", "afternoon_end"]
    assert names[-1] == ["6-afternoon_start", "6-afternoon_end"]
    assert BOTH_MORNING in pairs[0] and BOTH_MORNING not in pairs[1]


def test_one_wrong_day_saves_none_of_the_others(boss):
    response = boss.post(URL, STANDARD | {"6-afternoon_start": "14:00"})
    assert response.status_code == 200
    assert not WorkingDay.objects.exists()


def test_the_former_page_saves_nothing(boss):
    """Une page ouverte avant la mise à jour envoie sept jours, sans « Jours ouverts » : refusée
    sans rien enregistrer, la nouvelle page s'affiche (déploiement sans interruption)."""
    former = {
        f"{day}-{part}": value
        for day in range(5)
        for part, value in zip(PARTS, WEEKDAY, strict=True)
    }
    response = boss.post(URL, former)
    assert response.status_code == 200
    page = response.content.decode()
    assert NO_DAY in page and CLOSED_DAY.replace("'", "&#x27;") in page
    assert not WorkingDay.objects.exists()


def test_the_tracking_start_is_proposed_saved_and_journalled(boss):
    """Recette P50-1 (D-788) : « Heures suivies depuis le », proposé au premier du mois tant que
    rien n'est choisi, ajouté sous la confirmation des absences ; chaque changement au journal."""
    first = timezone.localdate().replace(day=1)
    page = boss.get(URL).content.decode()
    assert f'type="date" name="hours_since" value="{first:%Y-%m-%d}"' in page
    assert page.index('name="absences_tracked"') < page.index('name="hours_since"')
    assert not SiteSettings.objects.exists()  # proposé, pas enregistré
    boss.post(URL, STANDARD | {"hours_since": "2026-11-01"})
    assert SiteSettings.objects.get().hours_since == date(2026, 11, 1)
    boss.post(URL, STANDARD)
    assert SiteSettings.objects.get().hours_since is None
    assert journal()[1:] == [("hours_since", "", "01.11.2026"), ("hours_since", "01.11.2026", "")]


def test_a_start_in_the_future_is_asked_first(boss):
    """D-902 : d'ici là, aucune heure ne serait attendue de personne."""
    day = timezone.localdate() + timedelta(days=40)
    data = STANDARD | {"hours_since": day.isoformat()}
    page = boss.post(URL, data).content.decode()
    assert "est dans le futur" in page and hours_since() is None
    boss.post(URL, data | {"future_start": (day + timedelta(1)).isoformat()})
    assert hours_since() is None
    assert boss.post(URL, data | {"future_start": day.isoformat()}).status_code == 302
    assert hours_since() == day
    # Enregistrée, elle ne se redemande pas.
    assert boss.post(URL, data | {"absences_tracked": "on"}).status_code == 302
