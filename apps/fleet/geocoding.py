"""Conversion des adresses en coordonnées, par le serveur (lot F12, research.md R3 à R5, D-315).

Seule l'adresse d'un lieu part chez le fournisseur (rue, numéro, NPA, localité), jamais un nom
ni un identifiant (FR-010, SC-003). ``transport`` est le seul accès au réseau : les tests le
remplacent par un faux qui enregistre chaque demande (fixture ``geocoder``), et la connexion du
vrai y est bloquée (garde automatique de tests/conftest.py, revue R9).

États du cache (``GeocodedAddress``, une ligne par adresse normalisée de l'immeuble) :

- aucune ligne : jamais demandée ; demandée à la première carte qui la montre, dans les bornes ;
- ``placed`` : coordonnées contrôlées (numéro, NPA, boîte du pays), gardées, jamais redemandées ;
- ``not_found`` : introuvable, ambiguë, sans numéro ou hors du pays : redemandée après 7 jours ;
- ``failed`` : fournisseur injoignable, lent ou en erreur : redemandée après 15 minutes.

Un fournisseur qui répond 429 ou 403 est mis en pause dans la mémoire du processus (délai
annoncé ou 10 minutes ; 24 heures) : ses adresses attendent l'ouverture suivante, sans ligne
écrite. Bornes par ouverture de la carte : 25 adresses demandées, 3 secondes par appel,
8 secondes en tout. Les appels se font hors de toute transaction ; les résultats s'écrivent
ensuite en une instruction, dans une transaction courte (revue D3). Aucun journal ne porte une
adresse : le fournisseur, le code ou le type de l'erreur seulement.
"""

import calendar
import json
import logging
import math
import re
import time
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlencode

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.directory import normalize

from .models import Country, GeocodedAddress, Outcome

logger = logging.getLogger(__name__)

# Un appel : 3 secondes au plus pour sa réponse, plus une dernière lecture du réseau au pire
# (réponse envoyée au compte-gouttes coupée, ``_read_body``) ; réponse lue sur 256 Kio au
# plus (R5).
TIMEOUT = 3
MAX_BODY = 256 * 1024
# Bornes d'une ouverture de la carte (R5, SC-001) : au-delà, les adresses attendent la suivante.
MAX_ADDRESSES = 25
TOTAL_SECONDS = 8
# Moins d'une demi-seconde restante : aucun appel de plus (il serait coupé avant sa réponse).
LAST_CALL_SECONDS = 0.5
# Nouveaux essais (R5).
NOT_FOUND_RETRY = timedelta(days=7)
# Conservation (FR-034) : une adresse convertie s'efface après 13 mois sans servir à aucun lieu.
KEPT_MONTHS = 13
FAILED_RETRY = timedelta(minutes=15)
# Pauses d'un fournisseur (R5) : 429 (délai annoncé, sinon 10 minutes ; 24 heures au plus), 403.
BUSY_PAUSE = 10 * 60
REFUSED_PAUSE = 24 * 3600
PAUSE_KEY = "fleet-geocoder-pause-{}"
# Score minimal d'une réponse de la Géoplateforme (R4).
MIN_SCORE = 0.5
_NUMBER = re.compile(r"(\d+)([a-z]*)")


@dataclass(frozen=True)
class Reply:
    """Réponse d'un fournisseur : code HTTP, corps (au plus ``MAX_BODY`` + 1 octets : au-delà,
    la réponse est refusée) et délai annoncé par un 429 (« Retry-After »)."""

    status: int
    body: bytes = b""
    retry_after: str = ""


def _read_body(response, deadline: float, clock=time.monotonic) -> bytes:
    """Corps lu sur ``MAX_BODY`` + 1 octets au plus, avant ``deadline`` (horloge ``clock``) :
    une lecture du réseau n'attend que le délai de la connexion, et une réponse envoyée au
    compte-gouttes est coupée au délai de l'appel (``TimeoutError``, revue GStack du lot
    F12), au lieu de retenir l'ouverture de la carte."""
    chunks, size = [], 0
    while size <= MAX_BODY:
        if clock() > deadline:
            raise TimeoutError("réponse trop lente")
        chunk = response.read1(MAX_BODY + 1 - size)
        if not chunk:
            break
        chunks.append(chunk)
        size += len(chunk)
    return b"".join(chunks)


def transport(
    host: str, path: str, params: dict[str, str], headers: dict[str, str], timeout=TIMEOUT
) -> Reply:
    """``GET`` vers un hôte fixe, en HTTPS ; aucune redirection suivie (une réponse 3xx est rendue
    telle quelle et ne vaut rien) ; corps lu sur ``MAX_BODY`` + 1 octets au plus, dans le délai
    de l'appel (``_read_body``)."""
    deadline = time.monotonic() + timeout
    connection = HTTPSConnection(host, timeout=timeout)
    try:
        connection.request("GET", f"{path}?{urlencode(params)}", headers=headers)
        response = connection.getresponse()
        body = _read_body(response, deadline)
        return Reply(response.status, body, response.getheader("Retry-After") or "")
    finally:
        connection.close()


@dataclass(frozen=True)
class Box:
    """Boîte d'un pays (R3, R4) : contrôle de vraisemblance des coordonnées reçues."""

    south: float
    north: float
    west: float
    east: float

    def holds(self, latitude: float, longitude: float) -> bool:
        return self.south <= latitude <= self.north and self.west <= longitude <= self.east


@dataclass(frozen=True)
class Address:
    """Ce qui part chez le fournisseur : l'adresse seule (FR-010), telle qu'elle est écrite."""

    street: str
    number: str
    postal_code: str
    city: str

    @classmethod
    def of(cls, building) -> Address:
        return cls(
            " ".join(building.street.split()),
            " ".join(building.number.split()),
            building.postal_code.strip(),
            " ".join(building.city.split()),
        )

    @property
    def house(self) -> str:
        """Numéro normalisé (« 12 A » : « 12a ») ; tapé dans la rue (« Rue du Rhône 8 »), lu
        à la fin de la rue, comme la clé de l'immeuble. Vide s'il n'y en a pas, ou s'il ne se
        contrôle pas (« 12-14 ») : l'adresse ne peut pas être placée à coup sûr."""
        number = normalize.house_number(self.number)
        if not number:
            words = normalize.tokens(self.street)
            if len(words) > 2 and words[-2].isdigit() and re.fullmatch(r"[a-z]", words[-1]):
                number = words[-2] + words[-1]
            elif len(words) > 1:
                number = words[-1]
        return number if _NUMBER.fullmatch(number) else ""


def _number_in(number: str, words: list[str]) -> bool:
    """« 12 » écrit seul ; « 12a » écrit « 12a » ou « 12 a » ; jamais « 12 » pour « 12a »."""
    if number in words:
        return True
    digits, letters = _NUMBER.fullmatch(number).groups()
    return bool(letters) and (digits, letters) in zip(words, words[1:], strict=False)


def _finite(value) -> float | None:
    """Nombre fini lu d'une réponse, sinon ``None``."""
    try:
        number = float(value)
    except TypeError, ValueError:
        return None
    return number if math.isfinite(number) else None


class Provider:
    """Un service de conversion gratuit, sans clé ni compte : hôte fixe, demande faite de
    l'adresse seule, contrôle de la réponse et boîte du pays."""

    name = ""
    host = ""
    path = ""
    box = Box(0, 0, 0, 0)

    def params(self, address: Address) -> dict[str, str]:
        raise NotImplementedError

    def read(self, payload, address: Address) -> tuple[float, float] | None:
        """Coordonnées contrôlées, sinon ``None`` (introuvable, ambiguë ou hors du pays)."""
        raise NotImplementedError

    def inside(self, latitude, longitude) -> tuple[float, float] | None:
        latitude, longitude = _finite(latitude), _finite(longitude)
        if latitude is None or longitude is None or not self.box.holds(latitude, longitude):
            return None
        return latitude, longitude


class Swisstopo(Provider):
    """SearchServer de swisstopo pour un NPA à 4 chiffres (R3) : premier résultat d'origine
    « address », même numéro et même NPA, dans la boîte de la Suisse."""

    name = "swisstopo"
    host = "api3.geo.admin.ch"
    path = "/rest/services/ech/SearchServer"
    box = Box(45.8, 47.9, 5.9, 10.6)

    def params(self, address: Address) -> dict[str, str]:
        text = " ".join(
            part
            for part in (address.street, address.number, address.postal_code, address.city)
            if part
        )
        return {
            "type": "locations",
            "origins": "address",
            "sr": "4326",
            "limit": "5",
            "searchText": text,
        }

    def read(self, payload, address: Address) -> tuple[float, float] | None:
        results = payload.get("results") if isinstance(payload, dict) else None
        found = next(
            (
                item["attrs"]
                for item in (results if isinstance(results, list) else [])
                if isinstance(item, dict)
                and isinstance(item.get("attrs"), dict)
                and item["attrs"].get("origin") == "address"
            ),
            None,
        )
        if found is None:
            return None
        words = normalize.text(found.get("detail")).split()
        digits = _NUMBER.fullmatch(address.house).group(1)
        number = normalize.house_number(found.get("num"))
        if number not in (digits, address.house) or not _number_in(address.house, words):
            return None
        if address.postal_code not in words:
            return None
        return self.inside(found.get("lat"), found.get("lon"))


class Geoplateforme(Provider):
    """Géoplateforme de l'IGN pour un NPA à 5 chiffres (R4) : première entité « housenumber »,
    même NPA et même numéro, score d'au moins 0,5, dans la boîte de la France métropolitaine."""

    name = "geoplateforme"
    host = "data.geopf.fr"
    path = "/geocodage/search"
    box = Box(41.3, 51.1, -5.2, 9.6)

    def params(self, address: Address) -> dict[str, str]:
        text = " ".join(
            part
            for part in (address.number, address.street, address.postal_code, address.city)
            if part
        )
        return {"q": text, "index": "address", "limit": "5"}

    def read(self, payload, address: Address) -> tuple[float, float] | None:
        features = payload.get("features") if isinstance(payload, dict) else None
        found = next(
            (
                item
                for item in (features if isinstance(features, list) else [])
                if isinstance(item, dict)
                and isinstance(item.get("properties"), dict)
                and item["properties"].get("type") == "housenumber"
            ),
            None,
        )
        if found is None:
            return None
        properties = found["properties"]
        if str(properties.get("postcode", "")).strip() != address.postal_code:
            return None
        if normalize.house_number(properties.get("housenumber")) != address.house:
            return None
        score = _finite(properties.get("score"))
        if score is None or score < MIN_SCORE:
            return None
        geometry = found.get("geometry")
        point = geometry.get("coordinates") if isinstance(geometry, dict) else None
        if not isinstance(point, list) or len(point) != 2:
            return None
        return self.inside(point[1], point[0])  # [longitude, latitude]


PROVIDERS = {Country.SWITZERLAND: Swisstopo(), Country.FRANCE: Geoplateforme()}


def country_of(postal_code: str) -> str | None:
    """Pays déduit du NPA (R5) : 4 chiffres, la Suisse ; 5, la France ; sinon aucun."""
    code = postal_code.strip()
    if re.fullmatch(r"[0-9]{4}", code):
        return Country.SWITZERLAND
    if re.fullmatch(r"[0-9]{5}", code):
        return Country.FRANCE
    return None


def paused(provider: Provider) -> bool:
    return cache.get(PAUSE_KEY.format(provider.name)) is not None


def _pause(provider: Provider, seconds: int) -> None:
    cache.set(PAUSE_KEY.format(provider.name), True, timeout=seconds)


def resume_all() -> None:
    """Lève toutes les pauses (tests ; un redémarrage de l'application en fait autant)."""
    for provider in PROVIDERS.values():
        cache.delete(PAUSE_KEY.format(provider.name))


def _announced(value: str) -> int:
    """Délai annoncé par un 429, en secondes (10 minutes faute de délai lisible ; 24 heures au
    plus)."""
    value = value.strip()
    if not value.isdigit():
        return BUSY_PAUSE
    return min(max(int(value), 1), REFUSED_PAUSE)


# Réponse d'un appel : coordonnées, ``not_found``, ``failed``, ou attente (fournisseur en pause).
WAIT = "wait"
# Journal du serveur : le fournisseur, le code ou le type de l'erreur ; jamais l'adresse.
LOG_UNREACHABLE = "conversion des adresses : %s injoignable (%s)"
LOG_STATUS = "conversion des adresses : %s a répondu %s (%s)"


def _ask(provider: Provider, address: Address, timeout: float):
    headers = {"User-Agent": settings.FLEET_GEOCODER_USER_AGENT, "Accept": "application/json"}
    try:
        reply = transport(provider.host, provider.path, provider.params(address), headers, timeout)
    except (OSError, HTTPException, ValueError) as error:
        logger.warning(LOG_UNREACHABLE, provider.name, type(error).__name__)
        return Outcome.FAILED
    if reply.status == 429:
        _pause(provider, _announced(reply.retry_after))
        logger.warning(LOG_STATUS, provider.name, reply.status, "pause")
        return WAIT
    if reply.status == 403:
        _pause(provider, REFUSED_PAUSE)
        logger.warning(LOG_STATUS, provider.name, reply.status, "pause de 24 heures")
        return WAIT
    if reply.status != 200 or len(reply.body) > MAX_BODY:
        logger.warning(LOG_STATUS, provider.name, reply.status, "réponse refusée")
        return Outcome.FAILED
    try:
        payload = json.loads(reply.body)
    except ValueError:
        logger.warning(LOG_STATUS, provider.name, reply.status, "données illisibles")
        return Outcome.FAILED
    return provider.read(payload, address) or Outcome.NOT_FOUND


@dataclass(frozen=True)
class Located:
    """Résultat d'une ouverture : coordonnées par clé d'adresse, clés sans coordonnées (pas
    placées sur la carte pour l'instant) et nombre d'adresses laissées pour plus tard."""

    points: dict[str, tuple[Decimal, Decimal]]
    unplaced: frozenset[str]
    waiting: int


def _coordinate(value: float) -> Decimal:
    return Decimal(str(round(value, 6)))


def _row(key: str, country: str, outcome, now, today) -> GeocodedAddress:
    if isinstance(outcome, tuple):
        latitude, longitude = (_coordinate(value) for value in outcome)
        return GeocodedAddress(
            key=key,
            country=country,
            outcome=Outcome.PLACED,
            latitude=latitude,
            longitude=longitude,
            retry_after=None,
            converted_at=now,
            last_used=today,
        )
    retry = NOT_FOUND_RETRY if outcome == Outcome.NOT_FOUND else FAILED_RETRY
    return GeocodedAddress(
        key=key,
        country=country,
        outcome=outcome,
        latitude=None,
        longitude=None,
        retry_after=now + retry,
        converted_at=now,
        last_used=today,
    )


def known(keys) -> dict[str, GeocodedAddress]:
    """Adresses déjà converties, en une lecture (page de la carte : « Pas placé sur la carte »
    dès la page pour une adresse déjà introuvable)."""
    return {row.key: row for row in GeocodedAddress.objects.filter(key__in=set(keys))}


def locate(buildings) -> Located:
    """Coordonnées des immeubles des lieux du jour : celles du cache, plus les adresses nouvelles
    ou à réessayer, demandées dans les bornes (``FLEET_GEOCODING`` à ``off`` : aucune demande)."""
    now, today = timezone.now(), timezone.localdate()
    wanted: dict[str, object] = {}
    for building in buildings:
        wanted.setdefault(building.normalized_key, building)
    rows = known(wanted)
    points, unplaced, todo = {}, set(), []
    for key, building in wanted.items():
        row = rows.get(key)
        if row is not None and row.outcome == Outcome.PLACED:
            points[key] = (row.latitude, row.longitude)
        elif row is not None and row.retry_after is not None and row.retry_after > now:
            unplaced.add(key)
        else:
            todo.append((key, building))
    written, waiting = [], 0
    started, asked = time.monotonic(), 0
    for key, building in todo:
        unplaced.add(key)
        country = country_of(building.postal_code)
        if not settings.FLEET_GEOCODING or country is None:
            continue
        address, provider = Address.of(building), PROVIDERS[country]
        if not address.house:
            written.append(_row(key, country, Outcome.NOT_FOUND, now, today))
            continue
        left = TOTAL_SECONDS - (time.monotonic() - started)
        if asked >= MAX_ADDRESSES or left < LAST_CALL_SECONDS or paused(provider):
            waiting += 1
            continue
        asked += 1
        outcome = _ask(provider, address, min(TIMEOUT, left))
        if outcome == WAIT:
            waiting += 1
            continue
        row = _row(key, country, outcome, now, today)
        written.append(row)
        if row.outcome == Outcome.PLACED:
            points[key] = (row.latitude, row.longitude)
            unplaced.discard(key)
    used = [key for key, row in rows.items() if row.last_used < today]
    _save(written, used, today)
    return Located(points, frozenset(unplaced), waiting)


def _save(written: list[GeocodedAddress], used: list[str], today) -> None:
    """Une transaction courte : les résultats de l'ouverture en une instruction, sur la contrainte
    d'unicité de la clé ; puis le dernier usage des autres, au plus une fois par jour."""
    if not written and not used:
        return
    fresh = {row.key for row in written}
    with transaction.atomic():
        if written:
            GeocodedAddress.objects.bulk_create(
                written,
                update_conflicts=True,
                unique_fields=["key"],
                update_fields=[
                    "country",
                    "outcome",
                    "latitude",
                    "longitude",
                    "retry_after",
                    "converted_at",
                    "last_used",
                ],
            )
        stale = [key for key in used if key not in fresh]
        if stale:
            GeocodedAddress.objects.filter(key__in=stale, last_used__lt=today).update(
                last_used=today
            )


def months_before(day: date, months: int) -> date:
    """Le même jour, ``months`` mois plus tôt (le dernier du mois quand il n'existe pas)."""
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    last = calendar.monthrange(year, month + 1)[1]
    return date(year, month + 1, min(day.day, last))


def purge(today: date) -> int:
    """Effacement de la nuit (FR-034) : adresses converties qui n'ont servi à aucun lieu depuis
    13 mois. Rend leur nombre."""
    cutoff = months_before(today, KEPT_MONTHS)
    return GeocodedAddress.objects.filter(last_used__lt=cutoff).delete()[0]
