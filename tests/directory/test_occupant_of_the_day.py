"""L'occupant est celui du jour (recette, constat R09-2, D-777).

« Nouvel occupant » avec une date d'entrée à venir faisait de la future locataire l'occupante
actuelle le jour même : l'intervention suivante partait avec son nom et son téléphone, pendant que
l'habitant d'aujourd'hui n'était plus proposé. Chaque lecture passe maintenant par les dates, au
jour suisse. Noms et adresses fictifs.
"""

import re
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

from apps.core.models import AuditEntry
from apps.directory import search, services
from apps.directory.models import Occupancy
from apps.documents import places
from apps.interventions import tracking
from apps.interventions.models import ContactRole, Intervention
from tests import factories

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 22)
MOVE = date(2027, 3, 1)


@pytest.fixture
def clock(monkeypatch):
    """L'heure du serveur, en temps universel ; le jour lu est celui de la Suisse."""

    def at(year, month, day, hour=9, minute=0):
        now = datetime(year, month, day, hour, minute, tzinfo=UTC)
        monkeypatch.setattr(timezone, "now", lambda: now)

    at(2026, 12, 22)
    return at


@pytest.fixture
def office(login_client, bureau, clock):
    return login_client(bureau)


@pytest.fixture
def home(bureau, clock):
    """M. Nouveau habite là ; Mme Future est annoncée pour le 01.03.2027."""
    home = factories.location(designation="31", floor="3")
    home.now = factories.person(name="M. Nouveau Modèle", phone="078 000 91 02")
    home.later = factories.person(name="Mme Future Modèle", phone="078 000 91 03")
    services.record_occupant(
        location=home, person=home.now, start_date=date(2026, 1, 10), actor=bureau
    )
    services.record_occupant(location=home, person=home.later, start_date=MOVE, actor=bureau)
    return home


def _who(location, day=None):
    found = services.current_occupancy(location, day)
    return found.person if found else None


# La règle du jour ----------------------------------------------------------------------------


def test_the_announced_occupant_waits_for_the_day_of_entry(home):
    assert _who(home) == home.now
    assert services.next_occupancy(home).person == home.later
    assert _who(home, date(2027, 2, 28)) == home.now  # la veille
    assert _who(home, MOVE) == home.later  # le jour d'entrée, qui est le jour de sortie
    assert services.next_occupancy(home, MOVE) is None
    assert _who(home, date(2026, 1, 9)) is None  # avant toute entrée


def test_the_day_changes_at_swiss_midnight(home, clock):
    clock(2027, 2, 28, 22, 59)  # 23 h 59 en Suisse, le 28.02
    assert _who(home) == home.now
    clock(2027, 2, 28, 23, 0)  # minuit en Suisse : le 01.03, encore le 28.02 en temps universel
    assert _who(home) == home.later


def test_a_home_left_empty_has_no_occupant_from_the_day_of_departure(home):
    leaving = Occupancy.objects.get(person=home.later)
    leaving.end_date = date(2027, 6, 30)
    leaving.save()
    assert _who(home, date(2027, 6, 29)) == home.later
    assert _who(home, date(2027, 6, 30)) is None


def test_the_occupants_of_several_places_are_read_once(home, bureau, django_assert_num_queries):
    empty = factories.location(designation="32", floor="3")
    with django_assert_num_queries(1):
        found = services.current_occupants([home, empty])
        assert {place: row.person.name for place, row in found.items()} == {
            home.pk: "M. Nouveau Modèle"
        }


# Enregistrer ----------------------------------------------------------------------------------


def _rows(location) -> list[tuple]:
    rows = location.occupancies.order_by("start_date", "pk").values_list(
        "person__name", "start_date", "end_date"
    )
    return list(rows)


def test_someone_may_live_there_before_the_announced_occupant(home, bureau):
    """Un logement de passage en février : l'annoncée garde sa date."""
    guest = factories.person(name="M. Passage Exemple")
    services.record_occupant(location=home, person=guest, start_date=date(2027, 2, 1), actor=bureau)
    assert _rows(home) == [
        ("M. Nouveau Modèle", date(2026, 1, 10), date(2027, 2, 1)),
        ("M. Passage Exemple", date(2027, 2, 1), MOVE),
        ("Mme Future Modèle", MOVE, None),
    ]


def test_the_announced_occupant_who_comes_earlier_keeps_one_line(home, bureau):
    services.record_occupant(
        location=home, person=home.later, start_date=date(2027, 2, 1), actor=bureau
    )
    assert _rows(home) == [
        ("M. Nouveau Modèle", date(2026, 1, 10), date(2027, 2, 1)),
        ("Mme Future Modèle", date(2027, 2, 1), None),
    ]
    moved = AuditEntry.objects.get(action="occupancy.update")
    assert (moved.field, moved.old_value, moved.new_value) == (
        "start_date",
        "01.03.2027",
        "01.02.2027",
    )


def test_a_call_about_an_empty_home_fills_it_until_the_announced_day(home, bureau, clock):
    """Logement vide jusqu'au 01.03 : le contact « occupant » d'un appel y habite jusque-là."""
    Occupancy.objects.filter(person=home.now).delete()
    caller = factories.person(name="Mme Appel Exemple")
    services.occupy_if_vacant(location=home, person=caller, start_date=TODAY, actor=bureau)
    assert _rows(home) == [
        ("Mme Appel Exemple", TODAY, MOVE),
        ("Mme Future Modèle", MOVE, None),
    ]


def test_a_call_naming_the_announced_occupant_does_not_move_her(home, bureau):
    Occupancy.objects.filter(person=home.now).delete()
    services.occupy_if_vacant(location=home, person=home.later, start_date=TODAY, actor=bureau)
    assert _rows(home) == [("Mme Future Modèle", MOVE, None)]


def test_an_entry_before_the_last_one_who_left_asks_for_his_date(home, office):
    """Logement vide : la date du dernier occupant, même sorti, reste la limite ; elle se corrige
    sur la même page (R09-4)."""
    Occupancy.objects.filter(person=home.later).delete()
    Occupancy.objects.filter(person=home.now).update(end_date=date(2026, 6, 30))
    url = reverse("directory:occupant", args=[home.pk])
    page = office.post(url, {"name": "Trop Tôt", "start_date": "2025-12-31"}).content.decode()
    assert "M. Nouveau Modèle habitait là depuis le 10.01.2026 : corrigez aussi sa date" in page
    assert home.occupancies.count() == 1


# Les écrans -----------------------------------------------------------------------------------


def test_the_home_sheet_names_today_then_the_next(office, home):
    page = office.get(reverse("directory:location", args=[home.pk])).content.decode()
    rows = [strip_tags(row) for row in re.findall(r'<li class="occ-row">(.*?)</li>', page, re.S)]
    read = [" ".join(row.split()) for row in rows]
    assert read == [
        "Mme Future Modèle À partir du 01.03.2027 078 000 91 03 "
        "Modifier les dates de Mme Future Modèle",
        "M. Nouveau Modèle Occupant actuel Du 10.01.2026 au 01.03.2027 078 000 91 02 "
        "Modifier les dates de M. Nouveau Modèle",
    ]
    assert 'href="tel:0780009102"' in page
    form = office.get(reverse("directory:occupant", args=[home.pk])).content.decode()
    assert "Occupant actuel : <strong>M. Nouveau Modèle</strong>" in form
    assert "À partir du 01.03.2027 : <strong>Mme Future Modèle</strong>." in form


def test_the_building_sheet_says_who_lives_where_today(office, home):
    """R09-12 : dans un immeuble de vingt logements, vingt pages à ouvrir pour lire un nom."""
    building = home.building
    empty = factories.location(building, floor="7", designation="Vide")
    cellar = factories.location(building, kind="partie_commune", floor="", designation="Cave")

    def rows() -> dict[str, str]:
        page = office.get(reverse("directory:building", args=[building.pk])).content.decode()
        block = page[page.index('id="building-places"') :]
        found = re.findall(r'class="row-card" href="([^"]+)">(.*?)</a>', block)
        return {href: strip_tags(text) for href, text in found}

    with CaptureQueriesContext(connection) as before:
        shown = rows()
    # Le nom d'aujourd'hui, jamais celui qui doit encore arriver.
    assert shown == {
        reverse("directory:location", args=[home.pk]): f"{home.place} M. Nouveau Modèle",
        reverse("directory:location", args=[empty.pk]): empty.place,
        reverse("directory:location", args=[cellar.pk]): cellar.place,
    }
    for number in range(5):
        other = factories.location(building, floor=str(number + 10))
        person = factories.person(f"Personne {number}")
        Occupancy.objects.create(person=person, location=other, start_date=TODAY)
    with CaptureQueriesContext(connection) as after:
        assert len(rows()) == 8
    assert len(after) == len(before)


def test_the_person_sheet_does_not_say_since_for_a_day_to_come(office, home):
    page = office.get(reverse("directory:person", args=[home.later.pk])).content.decode()
    assert "À partir du 01.03.2027" in page and "Depuis le" not in page


def test_choosing_the_home_gives_who_lives_there_today(login_client, bureau, home, clock):
    url = reverse("directory:choose", args=["lieux"])
    page = login_client(bureau).get(url, {"id": home.pk}).content.decode()
    assert f'name="contact_id" value="{home.now.pk}"' in page
    clock(2027, 3, 1)
    page = login_client(bureau).get(url, {"id": home.pk}).content.decode()
    assert f'name="contact_id" value="{home.later.pk}"' in page


def test_the_suggestions_put_the_occupant_of_the_day_first(home, bureau):
    """Ni l'ancienne locataire (R09-22) ni la future ne passent devant l'occupant du jour."""
    former, later = factories.person(name="Aline Modèle"), factories.person(name="Basile Modèle")
    present = factories.person(name="Zoé Modèle")
    place = factories.location(home.building, designation="33", floor="3")
    for person, day in ((former, date(2020, 1, 1)), (present, TODAY), (later, MOVE)):
        services.record_occupant(location=place, person=person, start_date=day, actor=bureau)
    by_name = list(search.persons("mod"))
    assert by_name[-1] == present
    assert list(search.persons("mod", location=place)) == [present, *by_name[:-1]]
    assert search.current_places([former, present, later]) == {present.pk: place}


def test_the_intervention_compares_its_contact_with_who_lives_there_today(
    login_client, bureau, home, clock
):
    """La demande est à un tiers : elle le compare à l'occupant du jour, pas au dernier noté."""
    job = factories.intervention(
        bureau,
        location_=home,
        onsite_contact=factories.person("M. Tiers Modèle"),
        onsite_contact_role=ContactRole.OCCUPANT,
    )
    url = reverse("interventions:detail", args=[job.number])
    page = login_client(bureau).get(url).content.decode()
    block = page[page.index("Le répertoire note encore") :][:200]
    assert "M. Nouveau Modèle" in block and "Mme Future Modèle" not in page
    clock(2027, 3, 1)  # Mme Future est entrée depuis la demande : rien à redire
    page = login_client(bureau).get(url).content.decode()
    assert "Le répertoire note encore" not in page


def test_searching_a_name_ignores_who_has_not_moved_in(home, bureau, clock):
    job = factories.intervention(bureau, location_=home)

    def found(text) -> list:
        listed = Intervention.objects.filter(tracking._search(text))
        filed = places._jobs(bureau, text)
        assert list(listed) == list(filed)
        return list(listed)

    assert found("nouveau") == [job]
    assert found("future") == []
    clock(2027, 3, 1)
    assert found("future") == [job]
    assert found("nouveau") == [job]  # l'ancien occupant se retrouve encore


# Une seule règle ------------------------------------------------------------------------------


def test_no_other_code_decides_who_lives_there():
    """Une occupation sans date de sortie peut commencer dans trois mois : personne ne la lit
    sans le jour (``OccupancyQuerySet``)."""
    apps = Path(__file__).resolve().parents[2] / "apps"
    wrong = []
    for path in apps.rglob("*.py"):
        name = path.relative_to(apps).as_posix()
        if "/migrations/" in name or name == "directory/models.py":
            continue
        text = path.read_text(encoding="utf-8")
        elsewhere = not name.startswith("directory/")
        by_hand = re.search(r"(?<!appointment_)\bend_date__isnull", text)
        by_day = r"on\(|during\(|entered\(|upcoming\("
        without_day = re.search(rf"Occupancy\.objects\.(?!{by_day})", text)
        if by_hand or (elsewhere and without_day):
            wrong.append(name)
    assert wrong == []
