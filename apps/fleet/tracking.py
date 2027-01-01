"""Réception des positions des traceurs (lot F12, spec 019, US4 ; D-311, D-316 à D-318,
contracts/positions.md, revue T8).

Coupée tant que les deux clés ne sont pas réunies : le secret du fournisseur posé sur le serveur
(``FLEET_TRACKER_SECRET``) et la réception activée par la Direction. Ordre des contrôles, celui
du contrat ; chacun répond avant de lire la suite :

1. méthode : POST seulement (la vue : 405) ;
2. secret posé sur le serveur, 32 caractères au moins : sinon 404 ;
3. en-tête ``Authorization: Bearer <secret>``, comparé à temps constant : sinon 404 ; jusqu'ici,
   aucune lecture de la base ;
4. adresse sans paramètres : sinon 400 ;
5. taille : corps lu depuis le flux, 2 049 octets au plus, même envoyé par morceaux et sans
   ``Content-Length`` ; au-delà de 2 048 octets, 413 ;
6. réception activée par la Direction : sinon 404 ;
7. champs du protocole OsmAnd, analysés par ``QueryDict`` de ces octets (jamais
   ``request.POST`` ni ``request.body``) ; texte non UTF-8, champ manquant ou invalide : 400 ;
8. traceur : celui d'un véhicule du parc, sinon 404 ;
9. date : mesure datée du futur (plus de 2 minutes) ou d'un jour de plus de 30 jours :
   ``ignored`` ;
10. heures de travail (D-317) : un jour ouvré (horaires des Paramètres, jours fériés et
    fermetures, comme le planning), dans une plage des horaires de ce jour (la pause de midi
    n'en est pas) ; sans horaires saisis, du lundi au vendredi de 7 h à 19 h : sinon ``ignored`` ;
11. fréquence et ordre, sous le verrou de la position du jour : même véhicule gardé il y a
    moins de 10 secondes : 429 (``Retry-After: 10``) ; mesure plus ancienne que la position
    gardée du même jour : ``ignored`` ; sinon ``ok``, position du jour créée ou remplacée (une
    création simultanée est départagée par l'unicité : la seconde reçoit 429).

Seuls l'identifiant du traceur (pour trouver le véhicule), la latitude, la longitude et l'heure
de la mesure sont lus ; vitesse, cap, altitude, batterie… ne sont jamais gardés (D-318). Aucune
position ni aucun secret dans un journal, une adresse ou une réponse.
"""

import hmac
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import TooManyFieldsSent
from django.db import IntegrityError, transaction
from django.http import QueryDict
from django.utils import timezone

from apps.core.working_hours import company_hours
from apps.interventions import planning
from apps.interventions.availability import DayHours

from .models import FleetSettings, Position, Vehicle

MAX_BODY = 2048
TOO_SOON_SECONDS = 10
FUTURE = timedelta(minutes=2)
KEPT_DAYS = 30
TRACKER_ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
COORDINATE = re.compile(r"[+-]?\d{1,3}(\.\d{1,12})?")
EPOCH = re.compile(r"\d{1,13}(\.\d{1,6})?")
DAY_TIME = re.compile(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}")
MAX_TIMESTAMP = 40
MILLISECONDS_FROM = 10**11  # au-delà, des millisecondes (l'an 5138 en secondes)
# Sans horaires saisis dans les Paramètres : du lundi au vendredi (``planning.working_day``),
# de 7 h à 19 h (D-317).
DEFAULT_HOURS = DayHours((7 * 60, 19 * 60))


@dataclass(frozen=True)
class Answer:
    """Réponse de la réception : code, corps texte court, attente demandée."""

    status: int
    body: str = ""
    retry_after: int | None = None


NOT_FOUND = Answer(404)
BAD_REQUEST = Answer(400, "bad request")
TOO_LARGE = Answer(413)
TOO_MANY = Answer(429, retry_after=TOO_SOON_SECONDS)
IGNORED = Answer(200, "ignored")
KEPT = Answer(200, "ok")


@dataclass(frozen=True)
class Reading:
    """Les seuls champs lus d'un envoi (D-318)."""

    tracker: str
    latitude: Decimal
    longitude: Decimal
    measured_at: datetime


def secret_set() -> bool:
    """Le secret du fournisseur est posé (32 caractères au moins) ; jamais montré."""
    return len(settings.FLEET_TRACKER_SECRET or "") >= settings.FLEET_TRACKER_SECRET_MIN_LENGTH


def _authorized(header: str) -> bool:
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return False
    return hmac.compare_digest(token.strip().encode(), settings.FLEET_TRACKER_SECRET.encode())


def _body(request) -> bytes:
    """2 049 octets au plus, lus depuis le flux : avec ``Content-Length``, le flux borné de
    Django ; sans (envoi par morceaux), le flux du serveur, que Django ne lit pas."""
    if request.META.get("CONTENT_LENGTH"):
        return request.read(MAX_BODY + 1)
    stream = request.META.get("wsgi.input")
    return stream.read(MAX_BODY + 1) if stream is not None else b""


def _coordinate(text: str | None, limit: int) -> Decimal | None:
    if not text or not COORDINATE.fullmatch(text):
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    if not -limit <= value <= limit:
        return None
    return value.quantize(Decimal("0.000001"))


def _moment(text: str | None) -> datetime | None:
    """Secondes ou millisecondes depuis 1970, ISO 8601 avec fuseau, ou date et heure sans
    fuseau (tenues pour UTC)."""
    if not text or len(text) > MAX_TIMESTAMP:
        return None
    try:
        if EPOCH.fullmatch(text):
            value = Decimal(text)
            if value >= MILLISECONDS_FROM:
                value /= 1000
            return datetime.fromtimestamp(float(value), tz=UTC)
        if not DAY_TIME.match(text):
            return None
        moment = datetime.fromisoformat(text)
    except ValueError, OverflowError, OSError, InvalidOperation:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _reading(raw: bytes) -> Reading | None:
    try:
        fields = QueryDict(raw.decode("utf-8"), encoding="utf-8")
    except UnicodeDecodeError, TooManyFieldsSent, ValueError:
        return None
    tracker = fields.get("id") or fields.get("deviceid") or ""
    latitude = _coordinate(fields.get("lat"), 90)
    longitude = _coordinate(fields.get("lon"), 180)
    measured_at = _moment(fields.get("timestamp"))
    if not TRACKER_ID.fullmatch(tracker) or None in (latitude, longitude, measured_at):
        return None
    return Reading(tracker, latitude, longitude, measured_at)


def at_work(moment: datetime) -> bool:
    """Heure de travail (D-317) : jour ouvré, dans une plage des horaires de ce jour."""
    local = timezone.localtime(moment)
    if not planning.working_day(local.date()):
        return False
    days = company_hours()
    hours = DayHours.of(days[local.weekday()]) if len(days) == 7 else DEFAULT_HOURS
    minute = local.hour * 60 + local.minute
    return any(start <= minute < end for start, end in hours.ranges())


def _keep(vehicle: Vehicle, reading: Reading, day: date, now: datetime) -> Answer:
    """Position du jour créée ou remplacée, sous le verrou de sa ligne."""
    with transaction.atomic():
        current = Position.objects.select_for_update().filter(vehicle=vehicle, day=day).first()
        if current is None:
            try:
                with transaction.atomic():
                    Position.objects.create(
                        vehicle=vehicle,
                        day=day,
                        measured_at=reading.measured_at,
                        latitude=reading.latitude,
                        longitude=reading.longitude,
                        received_at=now,
                    )
            except IntegrityError:
                return TOO_MANY  # une création simultanée du même jour l'a emporté
            return KEPT
        if now - current.received_at < timedelta(seconds=TOO_SOON_SECONDS):
            return TOO_MANY
        if reading.measured_at <= current.measured_at:
            return IGNORED
        current.measured_at = reading.measured_at
        current.latitude = reading.latitude
        current.longitude = reading.longitude
        current.received_at = now
        current.save(update_fields=["measured_at", "latitude", "longitude", "received_at"])
        return KEPT


def receive(request) -> Answer:
    """Les contrôles du contrat, dans son ordre (la méthode est vérifiée par la vue)."""
    if not secret_set() or not _authorized(request.META.get("HTTP_AUTHORIZATION", "")):
        return NOT_FOUND
    if request.META.get("QUERY_STRING"):
        return BAD_REQUEST
    raw = _body(request)
    if len(raw) > MAX_BODY:
        return TOO_LARGE
    if not FleetSettings.load().reception_on:
        return NOT_FOUND
    reading = _reading(raw)
    if reading is None:
        return BAD_REQUEST
    vehicle = Vehicle.objects.in_fleet().filter(tracker_id=reading.tracker).first()
    if vehicle is None:
        return NOT_FOUND
    now = timezone.now()
    # Avant tout calcul : une date au bout du calendrier ne se convertit pas en heure suisse.
    if not now - timedelta(days=KEPT_DAYS + 2) < reading.measured_at <= now + FUTURE:
        return IGNORED
    day = timezone.localtime(reading.measured_at).date()
    oldest = timezone.localtime(now).date() - timedelta(days=KEPT_DAYS)
    if day < oldest:
        return IGNORED
    if not at_work(reading.measured_at):
        return IGNORED
    return _keep(vehicle, reading, day, now)


def shown() -> bool:
    """Positions montrées à la Direction (FR-026) : seulement les deux clés réunies ; cachées dès
    la coupure ou le retrait du secret (CHK033)."""
    return secret_set() and FleetSettings.load().reception_on


def of_the_day(day: date) -> list[Position]:
    """Dernière position du jour de chaque véhicule du parc (une ligne par véhicule et par jour),
    dans l'ordre de la liste des véhicules. Jamais celle d'un autre jour (FR-034 : une position
    restaurée de plus de 30 jours n'est jamais montrée)."""
    return list(
        Position.objects.filter(day=day, vehicle__retired_at__isnull=True)
        .select_related("vehicle")
        .order_by("vehicle__name", "vehicle__plate", "vehicle__pk")
    )


def purge(today: date) -> int:
    """Effacement de la nuit (FR-027) : positions d'un jour de plus de 30 jours, une nuit
    manquée rattrapée la suivante (une position restaurée de plus de 30 jours aussi). Rend leur
    nombre ; aucune position au journal."""
    return Position.objects.filter(day__lt=today - timedelta(days=KEPT_DAYS)).delete()[0]
