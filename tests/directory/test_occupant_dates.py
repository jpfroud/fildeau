"""Corriger un occupant : ses dates, son départ, une ligne en trop (constat R09-4, D-782).

Une personne venue d'un bon « entrait » le jour du bon, même là depuis dix ans, et bloquait ensuite
la vraie date du suivant ; une faute restait dans l'historique, un logement vide gardait un
« occupant actuel ». Données fictives, horloge figée au 22.12.2026.
"""

import re
from datetime import UTC, date, datetime, timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.directory import services
from apps.directory.models import Occupancy, Person
from tests import factories
from tests.seen import opened, second_one_is_told

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 22)
FIRST, SECOND = date(2024, 1, 10), date(2026, 6, 1)


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 22, 9, 0, tzinfo=UTC))


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def home(bureau):
    """Mme Ancienne du 10.01.2024 au 01.06.2026, puis M. Nouveau."""
    home = factories.location(designation="31", floor="3")
    for name, day in (("Mme Ancienne Modèle", FIRST), ("M. Nouveau Modèle", SECOND)):
        services.record_occupant(
            location=home, person=factories.person(name), start_date=day, actor=bureau
        )
    home.before, home.now = home.occupancies.order_by("start_date")
    return home


def _url(occupancy, name="update") -> str:
    return reverse(f"directory:occupancy_{name}", args=[occupancy.pk])


def _new(home) -> str:
    return reverse("directory:occupant", args=[home.pk])


def _save(client, occupancy, **dates):
    return client.post(_url(occupancy), opened(client, _url(occupancy)) | dates)


def _rows(home) -> list[tuple]:
    rows = home.occupancies.order_by("start_date", "pk")
    return list(rows.values_list("person__name", "start_date", "end_date"))


UNTOUCHED = [("Mme Ancienne Modèle", FIRST, SECOND), ("M. Nouveau Modèle", SECOND, None)]


# Les dates --------------------------------------------------------------------------------------


@pytest.mark.parametrize("day", [date(2026, 3, 15), date(2026, 9, 1)])
def test_the_former_leaves_the_day_the_next_one_enters(office, bureau, home, day):
    """Corrigée plus tôt ou plus tard, l'entrée de l'un reste la sortie de l'autre."""
    response = _save(office, home.now, start_date=day.isoformat())
    assert response.url == reverse("directory:location", args=[home.pk])
    assert _rows(home) == [
        ("Mme Ancienne Modèle", FIRST, day),
        ("M. Nouveau Modèle", day, None),
    ]
    page = office.get(response.url).content.decode()
    assert f"Sortie de Mme Ancienne Modèle : {day:%d.%m.%Y}." in page
    entry = AuditEntry.objects.get(action="occupancy.update", field="start_date")
    assert (entry.old_value, entry.new_value, entry.actor) == (
        "01.06.2026",
        f"{day:%d.%m.%Y}",
        bureau,
    )


def test_a_gap_noted_before_stays_unless_the_two_would_overlap(office, home):
    Occupancy.objects.filter(pk=home.before.pk).update(end_date=date(2026, 5, 1))
    _save(office, home.now, start_date="2026-05-15")
    assert _rows(home)[0][2] == date(2026, 5, 1)  # vide deux semaines : cela reste
    _save(office, home.now, start_date="2026-04-15")
    assert _rows(home)[0][2] == date(2026, 4, 15)


def _refused(client, occupancy, **dates) -> str:
    response = _save(client, occupancy, **dates)
    assert response.status_code == 200
    return response.content.decode()


def test_an_order_that_cannot_be_leads_to_the_dates_to_correct_first(office, home):
    page = _refused(office, home.now, start_date="2023-01-01")
    assert "Mme Ancienne Modèle habitait là depuis le 10.01.2024." in page
    assert f'<a href="{_url(home.before)}">Corriger ses dates</a>' in page
    page = _refused(office, home.before, end_date="2026-07-01")
    assert "M. Nouveau Modèle y entre le 01.06.2026" in page
    assert f'<a href="{_url(home.now)}">Corriger ses dates</a>' in page
    assert "y entre le 01.06.2026" in _refused(office, home.before, end_date="")
    late = {"start_date": "2026-08-01", "end_date": "2026-08-31"}
    assert "y entre le 01.06.2026" in _refused(office, home.before, **late)
    page = _refused(office, home.now, end_date="2026-01-01")
    assert escape("La sortie ne peut pas précéder l'entrée.") in page
    assert "Indiquez la date d" in _refused(office, home.now, start_date="")
    assert _rows(home) == UNTOUCHED


def test_nothing_changed_is_said_and_not_journaled(office, home):
    written = AuditEntry.objects.count()
    page = office.get(_save(office, home.now).url).content.decode()
    assert "Aucune modification." in page
    assert AuditEntry.objects.count() == written


def test_two_people_correct_the_same_line(office, login_client, direction, home):
    second_one_is_told(
        office,
        login_client(direction),
        _url(home.now),
        change={"start_date": "2026-05-01"},
        other={"start_date": "2026-04-01"},
        label="Entrée",
    )
    assert _rows(home)[1][1] == date(2026, 5, 1)


# Un départ ---------------------------------------------------------------------------------------


def test_a_departure_leaves_the_home_empty(office, bureau, home):
    sheet = office.get(reverse("directory:location", args=[home.pk])).content.decode()
    link = f"{_url(home.now)}?depart=1"
    assert f'href="{link}">Noter un départ</a>' in sheet
    page = office.get(link).content.decode()
    assert "<h1" in page and "Noter un départ" in page
    assert re.search(r'name="end_date"[^>]* value="2026-12-22"', page)  # proposé
    assert _rows(home) == UNTOUCHED  # pas encore enregistré
    office.post(link, opened(office, link) | {"end_date": "2026-12-22"})
    assert services.current_occupancy(home) is None
    sheet = office.get(reverse("directory:location", args=[home.pk])).content.decode()
    assert "Du 01.06.2026 au 22.12.2026" in sheet
    assert "Occupant actuel" not in sheet and "Noter un départ" not in sheet


def test_a_departure_to_come_keeps_the_occupant_until_that_day(office, home):
    _save(office, home.now, end_date="2027-01-31")
    assert services.current_occupancy(home) == home.now
    assert services.current_occupancy(home, date(2027, 1, 31)) is None
    page = office.get(f"{_url(home.now)}?depart=1").content.decode()
    assert "Noter un départ" not in page  # déjà noté : ses dates se corrigent
    assert 'value="2027-01-31"' in page


# Une ligne en trop -------------------------------------------------------------------------------


def test_removing_a_mistake_gives_the_place_back(office, bureau, home):
    page = office.get(_url(home.now)).content.decode()
    assert "Mme Ancienne Modèle reprend sa place." in page
    response = office.post(_url(home.now, "remove"))
    assert response.url == reverse("directory:location", args=[home.pk])
    assert _rows(home) == [("Mme Ancienne Modèle", FIRST, None)]
    assert Person.objects.filter(name="M. Nouveau Modèle").exists()  # sa fiche reste
    entry = AuditEntry.objects.get(action="occupancy.remove")
    assert entry.actor == bureau and "M. Nouveau Modèle" in entry.old_value
    assert "Mme Ancienne Modèle reprend sa place." in office.get(response.url).content.decode()


def test_removing_the_one_between_two_closes_the_gap(office, bureau, home):
    later = date(2027, 3, 1)
    services.record_occupant(
        location=home, person=factories.person("Mme Future"), start_date=later, actor=bureau
    )
    office.post(_url(home.now, "remove"))
    assert _rows(home) == [
        ("Mme Ancienne Modèle", FIRST, later),
        ("Mme Future", later, None),
    ]


def test_removing_the_oldest_touches_nobody_else(office, home):
    assert "reprend sa place" not in office.get(_url(home.before)).content.decode()
    office.post(_url(home.before, "remove"))
    assert _rows(home) == [("M. Nouveau Modèle", SECOND, None)]
    assert office.post(_url(home.before, "remove")).status_code == 404  # second appui


# « Nouvel occupant » avant le jour du bon --------------------------------------------------------


def test_the_real_entry_of_the_next_one_asks_for_the_date_of_the_former(office, bureau):
    """Venue d'un bon du 22.12.2026, elle habitait là depuis dix ans ; le suivant est là depuis le
    01.12.2026."""
    home = factories.location()
    former = factories.person("Mme Ancienne Modèle")
    services.record_occupant(location=home, person=former, start_date=TODAY, actor=bureau)
    page = office.get(_new(home)).content.decode()
    assert "previous_start" not in page
    data = {"contact_name": "M. Nouveau Modèle", "start_date": "2026-12-01"}
    page = office.post(_new(home), data).content.decode()
    assert "habite là depuis le 22.12.2026 : corrigez aussi sa date" in page
    assert escape("Date d'entrée de Mme Ancienne Modèle") in page
    assert re.search(r'name="previous_start"[^>]* value="2026-12-22"', page)
    page = office.post(_new(home), data | {"previous_start": "2026-12-22"}).content.decode()
    assert "Au plus tard le 01.12.2026" in page
    assert home.occupancies.count() == 1
    assert office.post(_new(home), data | {"previous_start": "2016-05-01"}).status_code == 302
    assert _rows(home) == [
        ("Mme Ancienne Modèle", date(2016, 5, 1), date(2026, 12, 1)),
        ("M. Nouveau Modèle", date(2026, 12, 1), None),
    ]


def test_the_corrected_date_respects_the_one_before(office, home):
    data = {"contact_name": "Mme Troisième", "start_date": "2024-02-01"}
    page = office.post(_new(home), data | {"previous_start": "2023-01-01"}).content.decode()
    assert "Mme Ancienne Modèle habitait là depuis le 10.01.2024." in page
    assert _rows(home) == UNTOUCHED


def test_the_same_person_again_leads_to_her_dates(office, home):
    data = {"contact_id": home.now.person.pk, "start_date": "2026-05-01"}
    page = office.post(_new(home), data).content.decode()
    assert "M. Nouveau Modèle habite là depuis le 01.06.2026." in page
    assert f'<a href="{_url(home.now)}">Corriger ses dates</a>' in page
    assert "previous_start" not in page
    assert _rows(home) == UNTOUCHED


# Droits ------------------------------------------------------------------------------------------


def test_only_the_office_corrects_an_occupant(login_client, bureau, technicien, home):
    outsider = factories.subcontractor(factories.company(bureau))
    for user in (technicien, outsider):
        client = login_client(user)
        assert client.get(_url(home.now)).status_code == 403
        data = {"start_date": "2020-01-01", "end_date": ""}
        assert client.post(_url(home.now), data).status_code == 403
        assert client.post(_url(home.now, "remove")).status_code == 403
    assert _rows(home) == UNTOUCHED


def test_a_line_already_gone_is_not_found(office, home):
    gone = home.now
    office.post(_url(gone, "remove"))
    assert office.get(_url(gone)).status_code == 404


def test_the_list_reads_the_same_whatever_the_number_of_occupants(office, home):
    sheet = reverse("directory:location", args=[home.pk])
    office.get(sheet)
    with CaptureQueriesContext(connection) as two:
        office.get(sheet)
    for number in range(8):
        day = FIRST - timedelta(days=30 * (number + 1))
        Occupancy.objects.create(
            location=home,
            person=factories.person(f"Personne {number}"),
            start_date=day,
            end_date=day,
        )
    with CaptureQueriesContext(connection) as ten:
        page = office.get(sheet).content.decode()
    assert page.count('class="occ-row"') == 10
    assert len(ten) == len(two)
