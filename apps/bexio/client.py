"""Client de bexio (research.md R6, D-389) : le seul accès au réseau du lot.

- Adresses fixées dans le code ; seul remplacement : le faux bexio du kit local
  (``BEXIO_KIT_ORIGIN``, refusé sur un environnement protégé).
- Un appel : 10 s au plus ; un geste : 15 s au plus (``Deadline``) ; réponse lue jusqu'à 1 Mio.
- Chaque échec devient une sorte d'erreur (``Problem``) avec un message en français tiré d'une
  table du code : le texte de bexio n'est jamais montré, gardé ni journalisé.

Le renouvellement du jeton, la pause après un 429 et le nouvel essai après un 401 sont l'affaire
de ``connection.py``, seul à écrire la connexion (revue RV0).
"""

import io
import json
import ssl
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import urlencode, urlsplit

from django.conf import settings
from django.utils import timezone
from django.utils.formats import date_format
from django.views.decorators.debug import sensitive_variables

from .models import Problem

AUTH_ORIGIN = "https://auth.bexio.com"
API_ORIGIN = "https://api.bexio.com"
AUTH_PATH = "/realms/bexio/protocol/openid-connect/auth"
GRANT_PATH = "/realms/bexio/protocol/openid-connect/token"
REVOKE_PATH = "/realms/bexio/protocol/openid-connect/revoke"

CALL_SECONDS = 10
GESTURE_SECONDS = 15
MAX_BODY = 1024 * 1024
# Imbrication admise d'une réponse (revue de sécurité C6) : bexio rend des listes d'objets peu
# profondes ; au-delà, illisible, que la pile de la machine suffise ou non à la lire.
MAX_DEPTH = 32
QUOTE, BACKSLASH = ord('"'), ord("\\")
OPENING, CLOSING = frozenset(b"[{"), frozenset(b"]}")
PAUSE_DEFAULT = 60
PAUSE_MAX = 3600
USER_AGENT = "Fildeau"
CENT = Decimal("0.01")
AMOUNT_LIMIT = Decimal("1e10")  # colonnes des montants : 12 chiffres dont 2 décimales

MESSAGES = {
    Problem.UNREACHABLE: "bexio ne répond pas pour l'instant. Rien n'a été changé ; réessayez "
    "plus tard.",
    Problem.SLOW: "bexio répond trop lentement. Rien n'a été changé ; réessayez dans quelques "
    "minutes.",
    Problem.MAINTENANCE: "bexio est en maintenance. Rien n'a été changé ; réessayez plus tard.",
    Problem.RATE_LIMITED: "bexio demande d'attendre avant de nouvelles demandes. Réessayez après "
    "{until}.",
    Problem.FORBIDDEN: "bexio refuse ce geste : l'utilisateur bexio qui a relié le compte n'a pas "
    "ce droit. La Direction peut le vérifier dans bexio.",
    Problem.REFUSED: "bexio a refusé la demande. Rien n'a été changé ; vérifiez la fiche, puis "
    "réessayez.",
    Problem.UNREADABLE: "La réponse de bexio est illisible. Rien n'a été changé ; réessayez plus "
    "tard.",
    Problem.NOT_FOUND: "Introuvable dans bexio.",
    Problem.ERROR: "bexio a rencontré une erreur. Rien n'a été changé ; réessayez plus tard.",
    Problem.RENEW: "bexio est à reconnecter par la Direction (Paramètres, onglet « bexio ») : rien "
    "n'a été envoyé.",
}


class BexioError(Exception):
    """Une demande à bexio qui n'a pas abouti ; ``kind`` dit laquelle (research.md R6)."""

    def __init__(self, kind: str, *, status: int | None = None, pause: int | None = None):
        super().__init__(kind)
        self.kind = kind
        self.status = status
        self.pause = pause  # secondes d'attente demandées par bexio (429)
        self.until = None  # fin de la pause commune, posée par connection.py
        self.unsure = False  # une création a pu aboutir sans que la réponse revienne (D-889)

    @property
    def message(self) -> str:
        text = MESSAGES.get(self.kind, MESSAGES[Problem.ERROR])
        if "{until}" in text:
            until = self.until or timezone.now()
            text = text.format(until=date_format(timezone.localtime(until), "H:i"))
        return text

    @property
    def cause(self) -> str:
        """La première phrase du message, sans « Rien n'a été changé »."""
        return f"{self.message.partition('.')[0]}."


# Ces réponses ne disent pas si bexio a fait ce qu'on lui demandait.
NO_ANSWER = frozenset({Problem.UNREACHABLE, Problem.SLOW, Problem.UNREADABLE, Problem.ERROR})


@contextmanager
def creating():
    """Autour d'une création : sans vraie réponse, l'erreur porte ``unsure`` et l'écran ne promet
    pas que rien n'a été créé (D-889)."""
    try:
        yield
    except BexioError as error:
        error.unsure = error.kind in NO_ANSWER
        raise


@dataclass(frozen=True)
class Reply:
    """Ce que le transport a reçu : statut, en-têtes en minuscules, corps (1 Mio au plus)."""

    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    truncated: bool = False


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict[str, str]
    data: object


class Deadline:
    """Temps d'un geste (15 s) : chaque appel prend le reste, 10 s au plus."""

    def __init__(self, seconds: float = GESTURE_SECONDS, clock=time.monotonic):
        self._clock = clock
        self._end = clock() + seconds

    def timeout(self) -> float:
        remaining = self._end - self._clock()
        if remaining <= 0.5:
            raise BexioError(Problem.SLOW)
        return min(CALL_SECONDS, remaining)


def auth_origin() -> str:
    return settings.BEXIO_KIT_ORIGIN or AUTH_ORIGIN


def browser_auth_origin() -> str:
    """Origine de la page d'autorisation vue par le navigateur (le kit en a une autre)."""
    return settings.BEXIO_KIT_BROWSER_ORIGIN or AUTH_ORIGIN


def api_origin() -> str:
    return settings.BEXIO_KIT_ORIGIN or API_ORIGIN


def _allowed(url: str) -> bool:
    parts = urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    if settings.BEXIO_KIT_ORIGIN and origin == settings.BEXIO_KIT_ORIGIN:
        return True
    return origin in (AUTH_ORIGIN, API_ORIGIN)


class _Bounded(io.RawIOBase):
    """Lecture d'une réponse sous une échéance absolue (revue de sécurité du lot F13, C2) : chaque
    attente ne dure que le temps qui reste, si bien qu'un bexio qui répond goutte à goutte est
    coupé à l'échéance, en-têtes compris, au lieu de garder le fil indéfiniment."""

    def __init__(self, sock, end: float):
        super().__init__()
        self._sock = sock
        self._end = end

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        remaining = self._end - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        self._sock.settimeout(remaining)
        return self._sock.recv_into(buffer)


class _BoundedSocket:
    """La connexion ouverte : sa réponse se lit sous l'échéance (``_Bounded``), le reste passe.

    Quand bexio annonce la fin de la connexion (HTTP/1.0, « Connection: close »), http.client
    lâche la socket dès les en-têtes lus et compte sur ``socket.makefile`` pour la garder ouverte
    jusqu'à la fin du corps. Ici, c'est ``transport`` qui la ferme, une fois la réponse lue
    (revue GStack des corrections de sécurité, C2)."""

    def __init__(self, sock, end: float):
        self._sock = sock
        self._end = end

    def makefile(self, *args, **kwargs):
        return io.BufferedReader(_Bounded(self._sock, self._end))

    def close(self) -> None:
        """Rien ici : ``transport`` ferme la socket après la lecture du corps."""

    def __getattr__(self, name):
        return getattr(self._sock, name)


@sensitive_variables()
def transport(method: str, url: str, *, headers: dict, body: bytes | None, timeout: float):
    """Le seul accès au réseau (HTTPS ; HTTP seulement vers le faux bexio du kit).

    Joindre chaque adresse de bexio et établir le chiffrement ont chacun ``timeout`` au plus ;
    l'envoi de la demande et la lecture de la réponse finissent au plus tard ``timeout`` après le
    début de l'appel (C2)."""
    end = time.monotonic() + timeout
    parts = urlsplit(url)
    if parts.scheme == "https":
        connection = HTTPSConnection(parts.hostname, parts.port or 443, timeout=timeout)
    else:
        connection = HTTPConnection(parts.hostname, parts.port or 80, timeout=timeout)
    target = parts.path + (f"?{parts.query}" if parts.query else "")
    sock = None
    try:
        connection.connect()
        sock = connection.sock
        remaining = end - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        sock.settimeout(remaining)  # l'envoi aussi finit à l'échéance
        connection.sock = _BoundedSocket(sock, end)
        connection.request(method, target, body=body, headers=headers)
        answer = connection.getresponse()
        content = answer.read(MAX_BODY + 1)
        return Reply(
            status=answer.status,
            headers={key.lower(): value for key, value in answer.getheaders()},
            body=content[:MAX_BODY],
            truncated=len(content) > MAX_BODY,
        )
    finally:
        connection.close()
        if sock is not None:
            sock.close()


def pause_seconds(headers: dict[str, str]) -> int:
    """Attente demandée par bexio (``RateLimit-Reset``, ``Retry-After``), bornée à une heure."""
    for name in ("ratelimit-reset", "retry-after"):
        value = headers.get(name, "").strip()
        if value.isascii() and value.isdecimal() and len(value) <= 9:
            return max(1, min(int(value), PAUSE_MAX))
    return PAUSE_DEFAULT


def _kind(status: int) -> str:
    return {
        401: Problem.RENEW,
        403: Problem.FORBIDDEN,
        404: Problem.NOT_FOUND,
        400: Problem.REFUSED,
        422: Problem.REFUSED,
        429: Problem.RATE_LIMITED,
        503: Problem.MAINTENANCE,
    }.get(status, Problem.ERROR)


@sensitive_variables()
def request(
    method: str,
    url: str,
    *,
    deadline: Deadline,
    token: str | None = None,
    json_body=None,
    form: dict | None = None,
) -> Response:
    """Une demande à bexio ; rend la réponse lue ou lève ``BexioError``."""
    if not _allowed(url):
        raise BexioError(Problem.REFUSED)
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    body = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if json_body is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(json_body).encode()
    elif form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        body = urlencode(form).encode()
    try:
        reply = transport(method, url, headers=headers, body=body, timeout=deadline.timeout())
    except TimeoutError:
        raise BexioError(Problem.SLOW) from None
    except ssl.SSLError, OSError, HTTPException:
        raise BexioError(Problem.UNREACHABLE) from None
    except ValueError:
        # En-tête refusé par http.client (jeton malformé) : son texte, qui porterait le jeton,
        # n'est ni gardé ni attaché à l'erreur (revue de sécurité du lot F13, C5).
        raise BexioError(Problem.UNREADABLE) from None
    if reply.status >= 300:
        if (
            reply.status == 400
            and url.endswith(GRANT_PATH)
            and _oauth_error(reply)
            in (
                "invalid_grant",
                "invalid_client",
            )
        ):
            raise BexioError(Problem.RENEW, status=400)
        pause = pause_seconds(reply.headers) if reply.status == 429 else None
        raise BexioError(_kind(reply.status), status=reply.status, pause=pause)
    if reply.truncated:
        raise BexioError(Problem.UNREADABLE, status=reply.status)
    if not reply.body.strip():
        return Response(reply.status, reply.headers, None)
    try:
        data = _json(reply.body)
    except ValueError, RecursionError:
        raise BexioError(Problem.UNREADABLE, status=reply.status) from None
    return Response(reply.status, reply.headers, data)


def _json(body: bytes):
    """JSON d'une réponse de bexio, en UTF-8 seulement (RFC 8259 ; marque d'ordre admise) :
    le décodeur lit ainsi les octets que ``too_deep`` a comptés. En UTF-16 ou UTF-32, que
    ``json.loads`` reconnaît, l'imbrication échappait au compte (revue GStack du correctif C6)."""
    if too_deep(body):
        raise ValueError("imbrication")
    return json.loads(body.decode("utf-8-sig"))


def too_deep(body: bytes) -> bool:
    """Réponse imbriquée sur plus de ``MAX_DEPTH`` niveaux (tableaux et objets), lue octet par
    octet hors des chaînes : refusée avant le décodage, sur toute machine (C6)."""
    depth = 0
    inside = escaped = False
    for byte in body:
        if inside:
            if escaped:
                escaped = False
            elif byte == BACKSLASH:
                escaped = True
            elif byte == QUOTE:
                inside = False
        elif byte == QUOTE:
            inside = True
        elif byte in OPENING:
            depth += 1
            if depth > MAX_DEPTH:
                return True
        elif byte in CLOSING:
            depth -= 1
    return False


def read_id(row) -> int | None:
    """Identifiant d'un objet lu dans bexio : entier positif qui tient dans la colonne (18 chiffres
    au plus), sinon ``None``."""
    text = str(row.get("id")) if isinstance(row, dict) else ""
    if text.isascii() and text.isdecimal() and len(text) <= 18 and int(text) > 0:
        return int(text)
    return None


def bexio_id(row) -> int:
    """Identifiant exigé là où Fildeau écrit : sans lui, la réponse est illisible (revue GStack du
    lot F13)."""
    value = read_id(row)
    if value is None:
        raise BexioError(Problem.UNREADABLE)
    return value


def read_amount(value) -> Decimal | None:
    """Montant lu dans bexio, au centime, s'il est fini et tient dans une colonne de montant ;
    sinon ``None`` (acomptes, devis : revue de sécurité du lot F13, C6)."""
    try:
        amount = Decimal(str(value)).quantize(CENT)
    except InvalidOperation, ValueError:
        return None
    return amount if amount.is_finite() and abs(amount) < AMOUNT_LIMIT else None


def bexio_status(value) -> int | None:
    """État d'un document lu dans bexio (``kb_item_status_id``) : un entier de trois chiffres au
    plus, sinon inconnu ; une valeur inattendue ne bloque jamais l'enregistrement d'une ligne."""
    text = str(value)
    return int(text) if text.isascii() and text.isdecimal() and len(text) <= 3 else None


def _oauth_error(reply: Reply) -> str:
    try:
        data = _json(reply.body)
    except ValueError, RecursionError:
        return ""
    return data.get("error", "") if isinstance(data, dict) else ""
