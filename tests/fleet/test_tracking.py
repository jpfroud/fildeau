"""Réception des positions des traceurs (lot F12, spec 019, US4, T038 ; contracts/positions.md,
D-311, D-316 à D-318), dans l'ordre des contrôles du contrat. Un lundi à 10 h (heure de
Genève) ; secret d'essai fictif, sans valeur ; données fictives seulement."""

import io
import logging
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from urllib.parse import urlencode

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core.models import SiteSettings, WorkingDay
from apps.fleet.models import FleetSettings, Position, Vehicle
from apps.staff import holidays

pytestmark = pytest.mark.django_db

BEARER = "b" * 40  # secret d'essai fictif
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)  # lundi 14.12.2026, 10 h à Genève
FORM = "application/x-www-form-urlencoded"


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    moment = {"now": NOW}
    monkeypatch.setattr(timezone, "now", lambda: moment["now"])
    return moment


@pytest.fixture
def armed(settings):
    """Les deux clés : le secret posé sur le serveur, la réception activée par la Direction."""
    settings.FLEET_TRACKER_SECRET = BEARER
    FleetSettings.objects.create(
        pk=1, reception_on=True, informed_on=date(2026, 12, 1), rules_confirmed=True
    )


@pytest.fixture
def van():
    return Vehicle.objects.create(name="Fourgon 1", plate="GE 1", tracker_id="traceur-1")


def _stamp(moment: datetime) -> str:
    return str(int(moment.timestamp()))


def _body(**fields) -> str:
    values = {
        "id": "traceur-1",
        "lat": "46.2044",
        "lon": "6.1432",
        "timestamp": _stamp(NOW - timedelta(minutes=1)),
    }
    values.update(fields)
    return urlencode({key: value for key, value in values.items() if value is not None})


def _send(client, body, *, header=f"Bearer {BEARER}", path=None, **extra):
    if header is not None:
        extra["HTTP_AUTHORIZATION"] = header
    return client.post(path or reverse("fleet:tracker"), body, content_type=FORM, **extra)


def _answer(response) -> tuple[int, str]:
    return response.status_code, response.content.decode()


# Méthode, secret, en-tête : rien n'est lu de la base -------------------------------------


@pytest.mark.parametrize("method", ["get", "put", "delete"])
def test_only_post_is_accepted(client, armed, van, method):
    assert getattr(client, method)(reverse("fleet:tracker")).status_code == 405


@pytest.mark.parametrize("value", ["", "s" * 31])
def test_without_a_secret_on_the_server_nothing_is_read(
    client, settings, van, value, django_assert_num_queries
):
    settings.FLEET_TRACKER_SECRET = value
    with django_assert_num_queries(0):
        response = _send(client, _body(), header=f"Bearer {value}")
    assert response.status_code == 404
    assert not Position.objects.exists()


@pytest.mark.parametrize(
    "header", [None, "Bearer " + "x" * 40, "Basic " + BEARER, BEARER, "Bearer", "Bearer  "]
)
def test_a_missing_or_wrong_header_is_404_without_reading_the_base(
    client, armed, van, header, django_assert_num_queries
):
    with django_assert_num_queries(0):
        response = _send(client, _body(), header=header)
    assert response.status_code == 404
    assert not Position.objects.exists()


def test_a_query_string_is_refused(client, armed, van, django_assert_num_queries):
    with django_assert_num_queries(0):
        response = _send(client, _body(), path=reverse("fleet:tracker") + "?id=traceur-1")
    assert _answer(response) == (400, "bad request")


# Taille -----------------------------------------------------------------------------------


def _padded(size: int) -> str:
    body = _body() + "&pad="
    return body + "x" * (size - len(body))


def test_a_body_over_2_kib_is_413_and_2_kib_is_read(client, armed, van):
    assert len(_padded(2049)) == 2049
    assert _send(client, _padded(2049)).status_code == 413
    assert not Position.objects.exists()
    assert _answer(_send(client, _padded(2048))) == (200, "ok")


@pytest.mark.parametrize(("size", "expected"), [(2049, 413), (5000, 413), (300, 200)])
def test_a_body_sent_in_chunks_is_read_from_the_stream(client, armed, van, size, expected):
    """Sans ``Content-Length`` (envoi par morceaux) : lu depuis le flux du serveur, 2 049
    octets au plus."""
    raw = _padded(size).encode()
    response = _send(client, b"", CONTENT_LENGTH="", **{"wsgi.input": io.BytesIO(raw)})
    assert response.status_code == expected


# Réception coupée, champs, traceur ----------------------------------------------------------


def test_the_reception_switched_off_is_404(client, settings, van):
    settings.FLEET_TRACKER_SECRET = BEARER
    assert _send(client, _body()).status_code == 404  # jamais activée
    FleetSettings.objects.create(pk=1, reception_on=False)
    assert _send(client, _body()).status_code == 404
    assert not Position.objects.exists()


@pytest.mark.parametrize(
    "fields",
    [
        {"id": None},
        {"id": "a b"},
        {"id": "x" * 65},
        {"lat": None},
        {"lat": "91"},
        {"lat": "abc"},
        {"lat": "nan"},
        {"lon": "-181"},
        {"lon": "1e5"},
        {"timestamp": None},
        {"timestamp": "hier"},
        {"timestamp": "2026-13-40 10:00:00"},
    ],
)
def test_an_invalid_field_is_400(client, armed, van, fields):
    assert _answer(_send(client, _body(**fields))) == (400, "bad request")
    assert not Position.objects.exists()


def test_text_that_is_not_utf8_is_400(client, armed, van):
    raw = _body().encode() + b"&note=\xff\xfe"
    assert _send(client, raw).status_code == 400


def test_deviceid_names_the_tracker_too(client, armed, van):
    body = _body(id=None) + "&deviceid=traceur-1"
    assert _answer(_send(client, body)) == (200, "ok")


def test_an_unknown_tracker_or_a_retired_vehicle_is_404(client, armed, van):
    assert _send(client, _body(id="traceur-inconnu")).status_code == 404
    van.retired_at = NOW
    van.save()
    assert _send(client, _body()).status_code == 404
    assert not Position.objects.exists()


# Date et heures de travail (D-317) ----------------------------------------------------------


@pytest.mark.parametrize(
    ("measured", "expected"),
    [
        (NOW + timedelta(minutes=3), "ignored"),  # futur de plus de 2 minutes
        (NOW + timedelta(minutes=1), "ok"),
        (NOW - timedelta(days=31), "ignored"),  # plus de 30 jours (un vendredi à 10 h)
        (NOW - timedelta(days=28), "ok"),  # un lundi à 10 h
    ],
)
def test_the_date_of_the_measure(client, armed, van, measured, expected):
    assert _answer(_send(client, _body(timestamp=_stamp(measured)))) == (200, expected)


@pytest.mark.parametrize(
    ("timestamp", "expected"),
    [
        ("2026-12-12 09:00:00", "ignored"),  # samedi
        ("2026-12-14 05:59:00", "ignored"),  # lundi 6 h 59 à Genève
        ("2026-12-14 06:00:00", "ok"),  # 7 h
        ("2026-12-14T08:30:00", "ok"),  # sans fuseau : UTC
        ("2026-12-14T08:30:00+01:00", "ok"),
        ("2026-12-14T08:30:00Z", "ok"),
        (str(int(datetime(2026, 12, 14, 8, 30, tzinfo=UTC).timestamp() * 1000)), "ok"),
    ],
)
def test_default_working_hours_are_monday_to_friday_7_to_19(
    client, armed, van, clock, timestamp, expected
):
    clock["now"] = datetime(2026, 12, 14, 17, 30, tzinfo=UTC)  # 18 h 30 à Genève
    assert _answer(_send(client, _body(timestamp=timestamp))) == (200, expected)


def test_seven_pm_is_after_work(client, armed, van, clock):
    clock["now"] = datetime(2026, 12, 14, 18, 30, tzinfo=UTC)
    late = _stamp(datetime(2026, 12, 14, 18, 0, tzinfo=UTC))  # 19 h à Genève
    assert _answer(_send(client, _body(timestamp=late))) == (200, "ignored")


@pytest.fixture
def company_hours():
    """Lundi à vendredi 07:30–12:00 et 13:00–17:00 (Paramètres)."""
    WorkingDay.objects.bulk_create(
        WorkingDay(weekday=weekday)
        if weekday >= 5
        else WorkingDay(
            weekday=weekday,
            morning_start=time(7, 30),
            morning_end=time(12),
            afternoon_start=time(13),
            afternoon_end=time(17),
        )
        for weekday in range(7)
    )
    SiteSettings.objects.update_or_create(pk=1, defaults={"company_name": ""})


@pytest.mark.parametrize(
    ("local", "expected"),
    [
        ((7, 15), "ignored"),
        ((7, 30), "ok"),
        ((12, 30), "ignored"),  # pause de midi
        ((13, 30), "ok"),
        ((17, 0), "ignored"),
    ],
)
def test_the_hours_of_the_settings_and_the_lunch_break(
    client, armed, van, clock, company_hours, local, expected
):
    clock["now"] = datetime(2026, 12, 14, 17, 0, tzinfo=UTC)  # 18 h à Genève
    hour, minute = local
    measured = datetime(2026, 12, 14, hour - 1, minute, tzinfo=UTC)  # heure d'hiver : UTC+1
    assert _answer(_send(client, _body(timestamp=_stamp(measured)))) == (200, expected)


def test_a_closed_day_is_after_work(client, armed, van, direction):
    holidays.add_closure(
        start_date=date(2026, 12, 14), end_date=date(2026, 12, 14), label="Inventaire",
        actor=direction,
    )  # fmt: skip
    assert _answer(_send(client, _body())) == (200, "ignored")


# Fréquence, ordre, ce qui est gardé ---------------------------------------------------------


def test_a_position_keeps_only_the_coordinates_and_the_time(client, armed, van):
    measured = NOW - timedelta(minutes=1)
    response = _send(client, _body(timestamp=_stamp(measured)) + "&speed=50&batt=80&bearing=90")
    assert _answer(response) == (200, "ok")
    assert response["Cache-Control"] == "no-store"
    assert "Set-Cookie" not in response
    kept = Position.objects.get()
    assert (kept.vehicle, kept.day, kept.measured_at) == (van, date(2026, 12, 14), measured)
    assert (kept.latitude, kept.longitude) == (Decimal("46.204400"), Decimal("6.143200"))
    assert kept.received_at == NOW


def test_ten_seconds_between_two_positions_then_the_day_is_replaced(client, armed, van, clock):
    assert _send(client, _body()).status_code == 200
    clock["now"] = NOW + timedelta(seconds=5)
    soon = _send(client, _body(timestamp=_stamp(NOW), lat="46.3"))
    assert soon.status_code == 429 and soon["Retry-After"] == "10"
    clock["now"] = NOW + timedelta(seconds=11)
    assert _answer(_send(client, _body(timestamp=_stamp(NOW), lat="46.3"))) == (200, "ok")
    kept = Position.objects.get()
    assert (kept.latitude, kept.measured_at) == (Decimal("46.300000"), NOW)


def test_an_older_measure_than_the_kept_one_is_ignored(client, armed, van, clock):
    assert _send(client, _body(timestamp=_stamp(NOW))).status_code == 200
    clock["now"] = NOW + timedelta(seconds=30)
    older = _body(timestamp=_stamp(NOW - timedelta(minutes=5)), lat="46.3")
    assert _answer(_send(client, older)) == (200, "ignored")
    assert Position.objects.get().latitude == Decimal("46.204400")


def test_a_simultaneous_creation_of_the_day_is_settled_by_uniqueness(
    client, armed, van, monkeypatch
):
    Position.objects.create(
        vehicle=van, day=date(2026, 12, 14), measured_at=NOW - timedelta(hours=1),
        latitude=Decimal("46.1"), longitude=Decimal("6.1"), received_at=NOW - timedelta(hours=1),
    )  # fmt: skip
    # La lecture sous verrou ne voit pas encore la ligne créée par l'autre requête.
    monkeypatch.setattr(Position.objects, "select_for_update", Position.objects.none)
    response = _send(client, _body())
    assert response.status_code == 429
    assert Position.objects.count() == 1


def test_the_reception_needs_no_csrf_token(armed, van):
    response = _send(Client(enforce_csrf_checks=True), _body())
    assert _answer(response) == (200, "ok")


def test_no_answer_writes_the_secret_the_tracker_or_a_position_to_the_logs(
    client, armed, van, caplog
):
    """Revue de sécurité du lot F12 (D-318) : quelle que soit la réponse (404, 400, 413, ok, 429,
    ignored), aucun journal ne porte le secret, l'identifiant du traceur ni une coordonnée."""
    caplog.set_level(logging.DEBUG)
    wrong = "c" * 40
    answers = [
        _send(client, _body(), header=f"Bearer {wrong}"),
        _send(client, _body(lat="x")),
        _send(client, _padded(4096)),
        _send(client, _body()),
        _send(client, _body()),
        _send(client, _body(timestamp=_stamp(NOW - timedelta(days=40)))),
    ]
    assert [_answer(response) for response in answers] == [
        (404, ""),
        (400, "bad request"),
        (413, ""),
        (200, "ok"),
        (429, ""),
        (200, "ignored"),
    ]
    assert caplog.records  # les 4xx passent bien par le journal de Django : le chemin seul
    for kept_out in (BEARER, wrong, "traceur-1", "46.2044", "6.1432"):
        assert kept_out not in caplog.text
