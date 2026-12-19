"""Conversion des adresses par le serveur (lot F12, spec 019, US1, research.md R3 à R5, D-315,
FR-009 à FR-011, SC-001 à SC-003). Faux transport seulement (fixture ``geocoder``) : aucun test
ne joint un vrai service, et aucune adresse, même fictive, ne part (D11)."""

import json
import logging
import threading
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.directory import normalize
from apps.fleet import geocoding, places
from apps.fleet.geocoding import Reply
from apps.fleet.models import GeocodedAddress, Outcome
from tests import factories

pytestmark = pytest.mark.django_db

SWISS_HOST, FRENCH_HOST = "api3.geo.admin.ch", "data.geopf.fr"
NOW = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)  # 9 h à Zurich, un lundi
MONDAY = date(2026, 12, 14)
# Valeurs fixes des demandes : tout autre mot envoyé doit venir de l'adresse (SC-003).
FIXED = {"locations", "address", "4326", "5"}


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    clock = {"now": NOW}
    monkeypatch.setattr(timezone, "now", lambda: clock["now"])
    return clock


def swiss(num="12", detail=None, lat=46.2044, lon=6.1432, origin="address", postal="1204"):
    detail = detail or f"rue des essais {num} {postal} exempleville 6621 exempleville ch ge"
    body = {"results": [{"attrs": {"origin": origin, "num": num, "detail": detail, "lat": lat,
                                    "lon": lon}, "weight": 100}]}  # fmt: skip
    return Reply(200, json.dumps(body).encode())


def french(housenumber="12", postcode="74100", score=0.96, lat=46.193173, lon=6.234064,
           kind="housenumber"):  # fmt: skip
    body = {"features": [{"geometry": {"type": "Point", "coordinates": [lon, lat]},
                          "properties": {"type": kind, "score": score, "postcode": postcode,
                                         "housenumber": housenumber}}]}  # fmt: skip
    return Reply(200, json.dumps(body).encode())


def place(number="12", postal="1204", street="Rue des Essais", city="Exempleville"):
    return factories.building(street=street, number=number, postal_code=postal, city=city)


def _row(building) -> GeocodedAddress:
    return GeocodedAddress.objects.get(key=building.normalized_key)


def _address_only(request, building) -> None:
    """SC-003 : l'adresse seule part (rue, numéro, NPA, localité), avec des paramètres fixes et
    deux en-têtes ; jamais un nom, un identifiant de Fildeau ni un autre texte."""
    allowed = set(
        normalize.text(
            f"{building.street} {building.number} {building.postal_code} {building.city}"
        ).split()
    )
    sent = set(normalize.text(" ".join(request.params.values())).split()) - FIXED
    assert sent <= allowed, sent - allowed
    assert request.headers == {"User-Agent": "geocodage/1.0", "Accept": "application/json"}


# Demandes : l'adresse seule, au bon fournisseur ------------------------------------------------


def test_a_swiss_address_is_asked_to_swisstopo_with_the_address_alone(geocoder):
    building = place()
    geocoder.reply(SWISS_HOST, swiss())
    found = geocoding.locate([building])
    [request] = geocoder.requests
    assert (request.host, request.path) == (SWISS_HOST, "/rest/services/ech/SearchServer")
    assert request.params == {
        "type": "locations",
        "origins": "address",
        "sr": "4326",
        "limit": "5",
        "searchText": "Rue des Essais 12 1204 Exempleville",
    }
    _address_only(request, building)
    assert request.timeout == 3
    assert found.points == {building.normalized_key: (Decimal("46.204400"), Decimal("6.143200"))}
    assert (found.unplaced, found.waiting) == (frozenset(), 0)
    row = _row(building)
    assert (row.country, row.outcome, row.retry_after) == ("CH", Outcome.PLACED, None)
    assert (row.converted_at, row.last_used) == (NOW, MONDAY)


def test_a_french_address_is_asked_to_the_geoplateforme(geocoder):
    building = place(postal="74100")
    geocoder.reply(FRENCH_HOST, french())
    found = geocoding.locate([building])
    [request] = geocoder.requests
    assert (request.host, request.path) == (FRENCH_HOST, "/geocodage/search")
    assert request.params == {
        "q": "12 Rue des Essais 74100 Exempleville",
        "index": "address",
        "limit": "5",
    }
    _address_only(request, building)
    assert found.points[building.normalized_key] == (Decimal("46.193173"), Decimal("6.234064"))
    assert _row(building).country == "FR"


def test_each_request_of_a_real_day_carries_the_address_alone(geocoder, bureau, technicien):
    """SC-003 sur chaque demande d'une journée : demandeur, personnes, intervenants, titre et
    numéros de Fildeau n'en sortent jamais."""
    for postal in ("1204", "1205", "74100"):
        factories.planned(
            bureau,
            [technicien],
            MONDAY,
            "matin",
            subject="Titre fictif Camille",
            location_=factories.location(place(postal=postal)),
        )
    geocoder.reply(SWISS_HOST, lambda request: swiss(postal=request.params["searchText"][-17:-13]))
    geocoder.reply(FRENCH_HOST, french())
    day = places.today(MONDAY)
    geocoding.locate(item.building for item in day)
    assert len(geocoder.requests) == 3
    for request, item in zip(geocoder.requests, day, strict=True):
        _address_only(request, item.building)


def test_the_user_agent_is_set_by_the_environment(geocoder, settings):
    settings.FLEET_GEOCODER_USER_AGENT = "geocodage/1.0 (contact fictif)"
    geocoder.reply(SWISS_HOST, swiss())
    geocoding.locate([place()])
    assert geocoder.requests[0].headers["User-Agent"] == "geocodage/1.0 (contact fictif)"


def test_an_address_without_a_number_is_not_found_without_asking(geocoder):
    building = place(number="")
    found = geocoding.locate([building])
    assert geocoder.requests == []
    assert found.unplaced == {building.normalized_key}
    assert _row(building).outcome == Outcome.NOT_FOUND


def test_a_number_typed_in_the_street_is_the_number(geocoder):
    building = place(number="", street="Rue des Essais 12")
    geocoder.reply(SWISS_HOST, swiss())
    assert geocoding.locate([building]).points


def test_the_switch_off_asks_nothing_and_keeps_the_known_points(geocoder, settings):
    settings.FLEET_GEOCODING = False
    known, new = place("1"), place("2")
    GeocodedAddress.objects.create(
        key=known.normalized_key, country="CH", outcome=Outcome.PLACED, latitude=46.2,
        longitude=6.1,
    )  # fmt: skip
    found = geocoding.locate([known, new])
    assert geocoder.requests == []
    assert set(found.points) == {known.normalized_key}
    assert (found.unplaced, found.waiting) == ({new.normalized_key}, 0)
    assert not GeocodedAddress.objects.filter(key=new.normalized_key).exists()


# Contrôles des réponses (R3, R4) --------------------------------------------------------------


@pytest.mark.parametrize(
    ("number", "reply", "placed"),
    [
        ("12", swiss(), True),
        ("12", swiss(num="11"), False),  # un autre numéro proposé en premier
        ("12", swiss(postal="1205"), False),  # un autre NPA
        ("12", swiss(lat=45.0), False),  # hors de la boîte de la Suisse
        ("12", swiss(lon=11.0), False),
        ("12", swiss(origin="gg25"), False),
        ("12", Reply(200, b'{"results": []}'), False),
        ("12", Reply(200, b'{"results": [{"attrs": "x"}]}'), False),
        ("12", swiss(lat="nan"), False),
        ("12a", swiss(num="12", detail="rue des essais 12a 1204 exempleville"), True),
        ("12 A", swiss(num="12", detail="rue des essais 12 a 1204 exempleville"), True),
        ("12", swiss(num="12", detail="rue des essais 12a 1204 exempleville"), False),
        ("12a", swiss(num="12", detail="rue des essais 12 1204 exempleville"), False),
    ],
)
def test_swiss_answers_are_checked(geocoder, number, reply, placed):
    building = place(number=number)
    geocoder.reply(SWISS_HOST, reply)
    found = geocoding.locate([building])
    assert bool(found.points) is placed
    assert _row(building).outcome == (Outcome.PLACED if placed else Outcome.NOT_FOUND)


@pytest.mark.parametrize(
    ("reply", "placed"),
    [
        (french(), True),
        (french(score=0.4), False),
        (french(postcode="74200"), False),
        (french(housenumber="14"), False),
        (french(kind="street"), False),
        (french(lat=52.0), False),  # hors de la boîte de la France métropolitaine
        (Reply(200, b'{"features": [{"properties": {"type": "housenumber"}}]}'), False),
        (Reply(200, b"[]"), False),
    ],
)
def test_french_answers_are_checked(geocoder, reply, placed):
    building = place(postal="74100")
    geocoder.reply(FRENCH_HOST, reply)
    assert bool(geocoding.locate([building]).points) is placed


# Échecs, nouveaux essais et pauses (R5) ------------------------------------------------------


def _unreachable(request):
    raise OSError("injoignable")


@pytest.mark.parametrize(
    "answer",
    [
        _unreachable,
        Reply(500),
        Reply(302, b""),  # aucune redirection suivie
        Reply(200, b"x" * (geocoding.MAX_BODY + 1)),  # réponse trop longue
        Reply(200, b"<html>"),
    ],
)
def test_a_failing_provider_is_asked_again_after_15_minutes(geocoder, on_monday, answer):
    building = place()
    geocoder.reply(SWISS_HOST, answer)
    found = geocoding.locate([building])
    assert (found.points, found.unplaced) == ({}, {building.normalized_key})
    row = _row(building)
    assert (row.outcome, row.retry_after) == (Outcome.FAILED, NOW + timedelta(minutes=15))
    on_monday["now"] = NOW + timedelta(minutes=14)
    assert geocoding.locate([building]).unplaced == {building.normalized_key}
    assert len(geocoder.requests) == 1
    on_monday["now"] = NOW + timedelta(minutes=15, seconds=1)
    geocoder.reply(SWISS_HOST, swiss())
    assert geocoding.locate([building]).points
    assert len(geocoder.requests) == 2
    assert _row(building).outcome == Outcome.PLACED


def test_a_not_found_address_is_asked_again_after_7_days(geocoder, on_monday):
    building = place()
    geocoder.reply(SWISS_HOST, swiss(num="11"))
    geocoding.locate([building])
    assert _row(building).retry_after == NOW + timedelta(days=7)
    on_monday["now"] = NOW + timedelta(days=6, hours=23)
    geocoding.locate([building])
    assert len(geocoder.requests) == 1
    on_monday["now"] = NOW + timedelta(days=7, seconds=1)
    geocoder.reply(SWISS_HOST, swiss())
    assert geocoding.locate([building]).points


@pytest.mark.parametrize(("announced", "seconds"), [("120", 120), ("", 600), ("demain", 600)])
def test_a_busy_provider_is_paused_and_its_addresses_wait(geocoder, announced, seconds):
    first, second, french_one = place("1"), place("2"), place("3", postal="74100")
    geocoder.reply(SWISS_HOST, Reply(429, b"", announced))
    geocoder.reply(FRENCH_HOST, french(housenumber="3"))
    found = geocoding.locate([first, second, french_one])
    assert [request.host for request in geocoder.requests] == [SWISS_HOST, FRENCH_HOST]
    assert found.waiting == 2
    assert found.unplaced == {first.normalized_key, second.normalized_key}
    assert set(found.points) == {french_one.normalized_key}
    assert not GeocodedAddress.objects.filter(outcome__in=[Outcome.FAILED, Outcome.NOT_FOUND])
    assert cache.get(geocoding.PAUSE_KEY.format("swisstopo")) is True
    assert geocoding.paused(geocoding.PROVIDERS["CH"])
    found = geocoding.locate([first])
    assert (len(geocoder.requests), found.waiting) == (2, 1)
    # Le délai annoncé est gardé (10 minutes faute de délai lisible).
    assert geocoding._announced(announced) == seconds


def test_a_refusing_provider_is_paused_for_a_day_and_logged_without_the_address(
    geocoder, caplog, monkeypatch
):
    paused = []
    monkeypatch.setattr(geocoding, "_pause", lambda provider, seconds: paused.append(seconds))
    building = place()
    geocoder.reply(SWISS_HOST, Reply(403))
    with caplog.at_level(logging.WARNING, logger="apps.fleet.geocoding"):
        found = geocoding.locate([building])
    assert (found.waiting, paused) == (1, [24 * 3600])
    [record] = caplog.records
    assert "swisstopo" in record.getMessage() and "403" in record.getMessage()


def test_the_server_log_never_carries_an_address(geocoder, caplog):
    answers = iter([Reply(500), Reply(200, b"<html>"), Reply(302)])
    geocoder.reply(SWISS_HOST, lambda request: next(answers))
    geocoder.reply(FRENCH_HOST, _unreachable)
    buildings = [place(str(n), street="Rue Fictive Camille") for n in (1, 2, 3)]
    with caplog.at_level(logging.DEBUG, logger="apps.fleet.geocoding"):
        geocoding.locate([*buildings, place("4", postal="74100", street="Rue Fictive Camille")])
    assert len(caplog.records) == 4
    for record in caplog.records:
        text = record.getMessage()
        assert "Fictive" not in text and "Camille" not in text and "1204" not in text
    assert "OSError" in caplog.records[-1].getMessage()


# Bornes d'une ouverture (R5, SC-001) ---------------------------------------------------------


def test_at_most_25_addresses_per_opening_and_the_rest_waits(geocoder):
    buildings = [place(str(n)) for n in range(1, 31)]
    geocoder.reply(SWISS_HOST, lambda request: swiss(num=request.params["searchText"].split()[3]))
    found = geocoding.locate(buildings)
    assert len(geocoder.requests) == 25
    assert (len(found.points), found.waiting, len(found.unplaced)) == (25, 5, 5)
    found = geocoding.locate(buildings)
    assert (len(geocoder.requests), len(found.points), found.waiting) == (30, 30, 0)


def test_at_most_8_seconds_per_opening(geocoder, monkeypatch):
    clock = {"now": 100.0}
    monkeypatch.setattr(geocoding.time, "monotonic", lambda: clock["now"])

    def slow(request):
        clock["now"] += request.timeout
        return swiss(num=request.params["searchText"].split()[3])

    geocoder.reply(SWISS_HOST, slow)
    found = geocoding.locate([place(str(n)) for n in range(1, 6)])
    assert [request.timeout for request in geocoder.requests] == [3, 3, 2]
    assert (len(found.points), found.waiting) == (3, 2)


# Cache (SC-002) et écritures (revue D3) --------------------------------------------------------


def test_a_placed_address_is_never_asked_again(geocoder, django_assert_num_queries):
    building = place()
    geocoder.reply(SWISS_HOST, swiss())
    geocoding.locate([building])
    with django_assert_num_queries(1):  # le cache seul, aucune écriture le même jour
        found = geocoding.locate([building, building])
    assert len(geocoder.requests) == 1
    assert found.points == {building.normalized_key: (Decimal("46.204400"), Decimal("6.143200"))}


def test_the_last_use_is_noted_at_most_once_a_day(geocoder, on_monday, django_assert_num_queries):
    building = place()
    GeocodedAddress.objects.create(
        key=building.normalized_key, country="CH", outcome=Outcome.PLACED, latitude=46.2,
        longitude=6.1, last_used=MONDAY - timedelta(days=40),
    )  # fmt: skip
    with django_assert_num_queries(4):  # lecture, puis transaction : point, mise à jour, fin
        geocoding.locate([building])
    assert _row(building).last_used == MONDAY
    with django_assert_num_queries(1):
        geocoding.locate([building])
    assert geocoder.requests == []


def test_the_results_are_written_in_one_statement(geocoder):
    buildings = [place("1"), place("2"), place("3", postal="74100")]
    geocoder.reply(SWISS_HOST, lambda request: swiss(num=request.params["searchText"].split()[3]))
    geocoder.reply(FRENCH_HOST, french(housenumber="9"))
    with CaptureQueriesContext(connection) as queries:
        geocoding.locate(buildings)
    writes = [
        q["sql"] for q in queries if q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE"))
    ]
    assert len(writes) == 1 and "ON CONFLICT" in writes[0]
    assert GeocodedAddress.objects.count() == 3
    assert set(GeocodedAddress.objects.values_list("outcome", flat=True)) == {
        Outcome.PLACED,
        Outcome.NOT_FOUND,
    }


@pytest.mark.django_db(transaction=True)
def test_two_openings_at_once_neither_wait_nor_clash(geocoder):
    """Deux ouvertures simultanées : les appels se font hors de toute transaction (chacune
    attend l'autre au milieu de son appel) puis chacune écrit sa ligne, sans erreur ni doublon."""
    building = place()
    meet = threading.Barrier(2, timeout=10)

    def answer(request):
        meet.wait()
        return swiss()

    geocoder.reply(SWISS_HOST, answer)
    found, errors = [], []

    def open_map():
        try:
            found.append(geocoding.locate([building]))
        except Exception as error:  # noqa: BLE001 — rapporté par l'assertion ci-dessous
            errors.append(error)
        finally:
            connection.close()

    threads = [threading.Thread(target=open_map) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert errors == []
    assert [len(item.points) for item in found] == [1, 1]
    assert len(geocoder.requests) == 2
    assert GeocodedAddress.objects.filter(key=building.normalized_key).count() == 1


class _Clock:
    """Horloge d'essai : avance seulement quand une lecture la fait avancer."""

    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class _Answer:
    """Réponse d'essai lue par ``read1`` : des morceaux donnés, chacun en ``seconds`` secondes."""

    def __init__(self, clock, parts=None, *, seconds=0, endless=b""):
        self.clock = clock
        self.parts = list(parts or [])
        self.seconds = seconds
        self.endless = endless
        self.reads = 0

    def read1(self, size):
        self.reads += 1
        self.clock.now += self.seconds
        part = self.parts.pop(0) if self.parts else self.endless
        return part[:size]


def test_a_trickling_answer_is_cut_at_the_deadline():
    """Revue GStack du lot F12 : une réponse envoyée au compte-gouttes (un octet par seconde) ne
    retient pas l'ouverture de la carte au-delà du délai de l'appel ; ``_ask`` la tient pour un
    fournisseur injoignable (``TimeoutError`` est une ``OSError``), redemandée après 15 minutes."""
    clock = _Clock()
    answer = _Answer(clock, seconds=1, endless=b"x")
    with pytest.raises(TimeoutError):
        geocoding._read_body(answer, clock.now + geocoding.TIMEOUT, clock=clock)
    assert answer.reads == geocoding.TIMEOUT + 1


def test_an_answer_in_parts_is_read_whole_within_the_deadline():
    clock = _Clock()
    answer = _Answer(clock, [b'{"results": ', b"[]}"])
    body = geocoding._read_body(answer, clock.now + geocoding.TIMEOUT, clock=clock)
    assert body == b'{"results": []}'


def test_a_huge_answer_is_read_on_256_kio_and_one_byte_at_most():
    clock = _Clock()
    answer = _Answer(clock, endless=b"x" * 100_000)
    body = geocoding._read_body(answer, clock.now + geocoding.TIMEOUT, clock=clock)
    assert len(body) == geocoding.MAX_BODY + 1
