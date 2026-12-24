"""Deux personnes corrigent la même fiche (D-661) : un véhicule et les onglets de « Paramètres »
(D-717 ; « Entreprise » : test_site_settings.py, « Conservation » : tests/staff/test_retention.py,
le coût horaire et les étapes : tests/worksites/test_stale_forms.py). La seconde, page ouverte
avant l'enregistrement de la première, est avertie ; la correction de la première reste. Mécanisme
commun : ``apps/core/seen.py``. Données fictives."""

import pytest
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.core.seen import LATEST
from apps.core.working_hours import LABELS, initial_values
from apps.fleet.forms import VehicleForm
from apps.fleet.models import Vehicle
from apps.interventions import phrases
from apps.interventions.models import StockPhrase
from apps.notifications.models import NotificationSettings
from apps.staff import holidays
from apps.stock.models import StockSettings
from tests.locks import race
from tests.seen import opened, second_one_is_told

pytestmark = pytest.mark.django_db


@pytest.fixture
def directions(login_client, direction, make_user):
    """Deux Directions, chacune dans son navigateur."""
    other = make_user("direction.deux", role="direction", first_name="Dora", last_name="Deux")
    return login_client(direction), login_client(other)


def test_vehicle_keeps_the_plate_just_corrected(login_client, bureau, direction):
    vehicle = Vehicle.objects.create(name="Fourgon 1", plate="GE 1")
    url = reverse("fleet:vehicle_edit", args=[vehicle.pk])
    second_one_is_told(
        login_client(bureau),
        login_client(direction),
        url,
        change={"plate": "GE 2"},
        other={"name": "Fourgon bleu"},
        label=str(VehicleForm.base_fields["plate"].label),
    )
    vehicle.refresh_from_db()
    assert (vehicle.plate, vehicle.name) == ("GE 2", "Fourgon 1")


def test_company_hours_keep_the_change_just_saved(directions):
    url = reverse("working_hours")
    usual = {"morning_start": "07:30", "morning_end": "12:00"}
    usual |= {"afternoon_start": "13:00", "afternoon_end": "17:00"}
    response = directions[0].post(url, {"days": ["0", "1", "2", "3", "4"], **usual})
    assert response.status_code == 302  # des horaires déjà réglés, comme au bureau
    second_one_is_told(
        *directions,
        url,
        change={"morning_start": "06:45"},
        other={"afternoon_end": "17:45"},
        label=LABELS["morning_start"],
    )
    assert str(initial_values()["morning_start"]).startswith("06:45")


def test_the_alert_delay_just_chosen_stays(directions):
    second_one_is_told(
        *directions,
        reverse("notifications:settings"),
        change={"alert_delay": "20"},
        other={"alert_delay": "45"},
        label="Délai avant l'alerte au bureau (minutes)",
    )
    assert NotificationSettings.load().alert_delay == 20


def test_saving_the_depot_page_as_it_was_never_turns_it_back_on(directions):
    """La seconde n'a rien coché : sa page montrait encore la case de l'ouverture."""
    second_one_is_told(
        *directions,
        reverse("stock:settings"),
        change={"notify_each_take": ""},
        other={},
        label="Prévenir la Direction à chaque prise",
    )
    assert StockSettings.load().notify_each_take is False
    assert AuditEntry.objects.filter(action="stock.settings.update").count() == 1


def test_a_phrase_just_reworded_stays(directions, direction):
    phrase = phrases.create("Joint remplacé.", actor=direction)
    second_one_is_told(
        *directions,
        reverse("phrases:update", args=[phrase.pk]),
        change={"text": "Joint remplacé, essai concluant."},
        other={"text": "Joint changé."},
        label="Phrase",
    )
    assert StockPhrase.objects.get().text == "Joint remplacé, essai concluant."


@pytest.mark.django_db(transaction=True)
def test_two_rewordings_at_once_never_both_pass(directions, direction):
    """La seconde attend le verrou de la liste, puis se compare à ce que la première a écrit."""
    phrase = phrases.create("Joint remplacé.", actor=direction)
    url = reverse("phrases:update", args=[phrase.pk])
    first, second = directions
    one, two = opened(first, url) | {"text": "Une"}, opened(second, url) | {"text": "Deux"}
    outcomes = race(
        lambda: first.post(url, one).status_code, lambda: second.post(url, two).status_code
    )
    assert outcomes == {"first": 302, "second": 200}
    assert StockPhrase.objects.get().text == "Une"


# Un réglage par onglet, et ce qu'une première personne y enregistre.
HOURS = {"morning_start": "07:30", "morning_end": "12:00"}
HOURS |= {"afternoon_start": "13:00", "afternoon_end": "17:00", "days": ["0", "1", "2", "3", "4"]}
TABS = {
    "/reglages/": {"company_name": "Exemple SA"},
    "/reglages/horaires/": HOURS,
    "/reglages/jours-feries/": {"canton": "GE"},
    "/conges/conservation/": {"retention_years": "10"},
    "/reglages/notifications/": {"alert_delay": "20"},
    "/depot/reglages/": {"notify_each_take": ""},
    "/reglages/cout-horaire/": {"hourly_rate": "65"},
    "/reglages/etapes-des-chantiers/": {"labels": "Dépose\nAppareillage"},
}


@pytest.mark.parametrize("url", TABS)
def test_a_tab_saved_as_it_was_says_so_with_the_same_words(login_client, direction, url):
    """Rien à écrire : les mêmes mots dans tous les onglets, en information (jamais en vert), et
    rien au journal."""
    client = login_client(direction)
    assert client.post(url, opened(client, url) | TABS[url]).status_code == 302
    client.get(url)  # la réussite du premier enregistrement se lit
    written = AuditEntry.objects.count()
    page = client.post(url, opened(client, url), follow=True).content.decode()
    assert '<li class="message info">Aucune modification.</li>' in page
    assert AuditEntry.objects.count() == written


# Jours fériés : le canton, et les jours que l'entreprise ne travaille pas ------------------------

HOLIDAYS = "/reglages/jours-feries/?annee=2026"
OBSERVED = "Jours fériés où l'entreprise est fermée"


def _codes(canton: str, year: int = 2026) -> list[str]:
    return [holiday.code for _, holiday in holidays.year_list(canton, year)]


def test_a_holiday_just_worked_is_not_closed_again(directions, direction):
    codes = _codes("GE")
    holidays.save_settings(canton="GE", observed=codes, actor=direction)
    second_one_is_told(
        *directions,
        HOLIDAYS,
        change={"observed": codes[1:]},
        other={"observed": codes[:-1]},
        label=OBSERVED,
    )
    assert holidays.current_settings().worked_holidays == [codes[0]]


def test_the_page_of_the_former_canton_changes_nothing(directions, direction):
    """Les cases d'un autre canton ne sont pas des erreurs de saisie : le bandeau dit tout."""
    holidays.save_settings(canton="GE", observed=_codes("GE"), actor=direction)
    first, second = directions
    late = opened(second, HOLIDAYS)
    assert first.post(HOLIDAYS, opened(first, HOLIDAYS) | {"canton": "VD"}).status_code == 302
    response = second.post(HOLIDAYS, late | {"observed": late["observed"][1:]})
    assert response.status_code == 200
    assert LATEST in response.content.decode()
    form = response.context["form"]
    assert f"(Canton, {OBSERVED})" in str(form.non_field_errors()).replace("&#x27;", "'")
    assert form["observed"].errors == [] and form["canton"].errors == []
    assert holidays.current_settings().canton == "VD"


def test_a_holiday_of_another_year_never_blocks_a_saving(directions, direction):
    """Neuchâtel ne connaît le lendemain de Noël que certaines années : l'enregistrer « travaillé »
    ces années-là ne bloque pas une page de 2026, où il ne se montre pas ; son choix reste."""
    year = next(year for year in range(2027, 2040) if "ne_dec_26" in _codes("NE", year))
    assert "ne_dec_26" not in _codes("NE")
    holidays.save_settings(
        canton="NE",
        observed=[item.code for item in holidays.canton_holidays("NE")],
        actor=direction,
    )
    first, second = directions
    late = opened(second, HOLIDAYS)
    other_year = HOLIDAYS.replace("2026", str(year))
    seen = opened(first, other_year)
    kept = [code for code in seen["observed"] if code != "ne_dec_26"]
    assert first.post(other_year, seen | {"observed": kept}).status_code == 302
    assert second.post(HOLIDAYS, late).status_code == 302
    assert holidays.current_settings().worked_holidays == ["ne_dec_26"]
