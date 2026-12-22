"""Relève de la boîte des bons, en lecture seule (FR-003 à FR-007, D-171, D-172, R3, R4).

Toutes les 5 minutes (minuteur du serveur, commande ``intake_fetch``) : IMAP sur TLS, certificat
et nom du serveur vérifiés ; la boîte est ouverte en lecture seule (EXAMINE) et chaque e-mail
lu par BODY.PEEK[] : rien n'est marqué, déplacé ni effacé. Sont gardés l'expéditeur, l'objet,
la date et les pièces jointes PDF ou photo, jamais le corps (FR-004). Chaque réponse du serveur
est contrôlée (R10). Un e-mail illisible devient une ligne « à lire dans la boîte des bons » et
la relève passe au suivant ; une panne l'arrête et l'e-mail est relu, trois fois au plus : il ne
bloque jamais la boîte (R4, D-553).

Seul module qui écrit l'état de la relève (MailboxState) ; les bons passent par ``services``
(R1). La configuration vient de l'environnement du seul conteneur de la relève, jamais des
réglages de Django ; le mot de passe n'est jamais écrit nulle part, ni affiché.
"""

import contextlib
import email
import email.errors
import email.header
import email.policy
import email.utils
import hashlib
import imaplib
import re
import ssl
import time
import unicodedata
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import pairwise

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import DatabaseError, DataError, IntegrityError, connection, transaction
from django.utils import timezone

from apps.core.uploads import HEIF_BRANDS, MEGABYTE, PDF
from apps.interventions import photos
from apps.interventions.attachments import MAX_FILES
from apps.interventions.models import MAX_ATTACHMENT_SIZE

from . import services
from .models import MailboxProblem, MailboxState, Problem, ReceivedOrder, Source

# Noms des variables de la relève : les mêmes dans deploy/bin/fildeau.py (test, R6).
HOST, PORT, USER, SECRET = (
    "FILDEAU_INTAKE_IMAP_HOST",
    "FILDEAU_INTAKE_IMAP_PORT",
    "FILDEAU_INTAKE_IMAP_USER",
    "FILDEAU_INTAKE_IMAP_PASSWORD",
)
ENVIRONMENT = (HOST, PORT, USER, SECRET)
DEFAULT_PORT = 993
FOLDER = "INBOX"
NETWORK_TIMEOUT = 30
PER_PASS = 50
PER_DAY = 300
# Durée d'une relève, sous la limite de systemd (4 minutes) ; aucun e-mail n'est commencé
# dans les 20 dernières secondes.
PASS_SECONDS = 200
EMAIL_MARGIN = 20
FIRST_DAYS = 30
MAX_MESSAGE = 30 * MEGABYTE
MAX_PARTS = 200
SMALL_IMAGE = 15 * 1024
MAX_TRIES = 3
HEADER_BYTES = 16 * 1024
RAW_HEADER = 2000
# Date d'envoi plausible (D-553) : l'horloge d'un expéditeur peut être fausse.
OLDEST_SENT = datetime(2000, 1, 1, tzinfo=UTC)
CLOCK_AHEAD = timedelta(days=1)
# Attente du tour de décodage : personne n'attend la relève (R7).
READ_WAIT = 90.0
READ_SECONDS = 15.0
# Verrou consultatif de PostgreSQL : une seule relève à la fois (étape 0).
LOCK_ID = 2_026_009_001

# Codes de sortie distincts pour systemd (contracts/routes.md).
OK, OTHER, OFF, AUTH, CONNECTION, LIMIT, BUSY = 0, 1, 3, 4, 5, 6, 7
EXIT_CODES = {
    "ok": OK,
    MailboxProblem.OTHER: OTHER,
    "off": OFF,
    MailboxProblem.AUTH: AUTH,
    MailboxProblem.CONNECTION: CONNECTION,
    MailboxProblem.CERTIFICATE: CONNECTION,
    MailboxProblem.LIMIT: LIMIT,
    "busy": BUSY,
}
_ADDRESS = re.compile(r"[^@\s]{1,64}@[^@\s]{1,252}\.[^@\s.]{2,63}")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_SIZE = re.compile(rb"RFC822\.SIZE (\d{1,12})")
# Débuts de fichiers image : une petite image est un logo, même annoncée autrement.
_IMAGE_MAGIC = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"BM")
# Raisons qui signalent un bon possible perdu : une ligne même si d'autres bons sont créés.
_LOST = (Problem.TOO_LARGE, Problem.HEIC)


class Failure(Exception):
    """Relève arrêtée : ``problem`` est un code de MailboxProblem."""

    def __init__(self, problem: str) -> None:
        super().__init__(problem)
        self.problem = problem


class Busy(Exception):
    """Tour de décodage pris trop longtemps : erreur passagère, l'e-mail sera relu."""


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    user: str
    password: str = field(repr=False)

    @classmethod
    def from_environ(cls, environ) -> Settings | None:
        values = {name: str(environ.get(name, "")).strip() for name in ENVIRONMENT}
        if not values[HOST] or not values[USER] or not values[SECRET]:
            return None
        try:
            port = int(values[PORT] or DEFAULT_PORT)
        except ValueError:
            return None
        return cls(values[HOST], port, values[USER], str(environ.get(SECRET, "")))

    @property
    def address(self) -> str:
        return self.user.lower()[:254]


# Lecture d'un e-mail ---------------------------------------------------------------------


def clean(text: str, limit: int) -> str:
    """Texte d'en-tête affichable : caractères de contrôle changés en espaces, autres
    caractères invisibles (sens d'écriture forcé, substituts) retirés, espaces réduits, coupé."""
    kept = []
    for char in text:
        kind = unicodedata.category(char)
        if kind == "Cc":
            kept.append(" ")
        elif not kind.startswith("C"):
            kept.append(char)
    return " ".join("".join(kept).split())[:limit]


def _unescaped(text: str) -> str:
    """En-tête en octets bruts (8 bits, sans encodage RFC 2047) : UTF-8, sinon Latin-1."""
    if not any("\udc80" <= char <= "\udcff" for char in text):
        return text
    data = text.encode("utf-8", "surrogateescape")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _raw_header(message, name: str) -> str:
    """Premier en-tête de ce nom tel que reçu, coupé ; vide si absent.

    Lu par ``raw_items`` : ``get`` remplacerait des octets bruts (8 bits) par « � » ; ici ils
    sont relus en UTF-8, sinon en Latin-1."""
    wanted = name.lower()
    try:
        for key, value in message.raw_items():
            if str(key).lower() == wanted:
                return _unescaped(str(value))[:RAW_HEADER]
    except LookupError, UnicodeError, ValueError, TypeError:
        return ""
    return ""


def _decoded(raw: str, limit: int) -> str:
    """Mots encodés (RFC 2047) décodés, nettoyé et coupé ; mal encodé : gardé brut (R11)."""
    try:
        text = str(email.header.make_header(email.header.decode_header(raw)))
    except LookupError, UnicodeError, ValueError, email.errors.HeaderParseError:
        text = raw
    return clean(text, limit)


def header_text(message, name: str, limit: int) -> str:
    """En-tête décodé, nettoyé et coupé ; jamais d'erreur sur un en-tête mal formé (R11)."""
    return _decoded(_raw_header(message, name), limit)


def sender_of(message) -> tuple[str, str]:
    """Adresse (minuscules, vide si invalide) et nom affiché de l'expéditeur.

    L'adresse est lue avant le décodage du nom : un nom encodé qui contient une virgule ou
    des chevrons (« Régie Fictive, Genève ») ne change pas l'adresse lue."""
    name, address = email.utils.parseaddr(_raw_header(message, "From"))
    address = address.strip().lower()
    if len(address) > 254 or not _ADDRESS.fullmatch(address):
        address = ""
    return address, _decoded(name, 200)


def sent_at_of(message) -> datetime | None:
    """Date d'envoi annoncée par l'expéditeur ; None (« Date inconnue ») si elle manque, ne se
    lit pas ou n'est pas plausible : avant ``OLDEST_SENT``, ou plus d'un jour après maintenant."""
    text = header_text(message, "Date", 200)
    try:
        sent = email.utils.parsedate_to_datetime(text)
    except TypeError, ValueError, IndexError, OverflowError:
        return None
    if sent.tzinfo is None:
        sent = sent.replace(tzinfo=UTC)
    return sent if OLDEST_SENT <= sent <= timezone.now() + CLOCK_AHEAD else None


def envelope_of(message, *, fallback: str) -> services.Envelope:
    """En-têtes gardés (FR-004) et clé de l'e-mail : empreinte du Message-ID, à défaut de
    « UIDVALIDITY:UID » (FR-006)."""
    sender, name = sender_of(message)
    message_id = header_text(message, "Message-ID", 998)
    source = f"id:{message_id}" if message_id else f"uid:{fallback}"
    return services.Envelope(
        sender=sender,
        sender_name=name,
        subject=header_text(message, "Subject", 300),
        sent_at=sent_at_of(message),
        message_key=hashlib.sha256(source.encode("utf-8", "replace")).hexdigest(),
    )


@dataclass
class Attachment:
    name: str
    content: bytes = field(repr=False)
    declared: str = ""


def _leaves(message) -> Iterator[tuple[object, bool]]:
    """Parties finales, dans l'ordre, 200 au plus, messages transférés compris ; vrai si la
    partie est dans un « multipart/related » (images intégrées au texte de l'e-mail)."""
    stack = [(message, False)]
    seen = 0
    while stack and seen < MAX_PARTS:
        part, related = stack.pop()
        seen += 1
        payload = part.get_payload()
        if isinstance(payload, list):
            inside = related or part.get_content_type() == "multipart/related"
            stack.extend((child, inside) for child in reversed(payload[:MAX_PARTS]))
            continue
        yield part, related


def _filename(part) -> str:
    try:
        name = part.get_filename() or ""
    except LookupError, UnicodeError, ValueError, TypeError:
        name = ""
    return clean(_unescaped(str(name)), 255)


def attachments_of(message) -> list[Attachment]:
    """Fichiers joints ; le texte de l'e-mail (corps, texte ou HTML) n'est jamais repris."""
    found = []
    for part, related in _leaves(message):
        declared = part.get_content_type()
        name = _filename(part)
        disposition = part.get_content_disposition()
        is_file = bool(name) or disposition == "attachment" or declared == PDF
        if not is_file and not declared.startswith("image/"):
            continue
        if related and declared.startswith("image/") and disposition != "attachment":
            continue  # image intégrée au texte (logo de signature, illustration)
        content = part.get_payload(decode=True)
        if isinstance(content, bytes) and content:
            found.append(Attachment(name or "piece-jointe", content, declared))
    return found


def _is_heif(content: bytes) -> bool:
    return content[4:8] == b"ftyp" and content[8:12] in HEIF_BRANDS


def _is_small_image(item: Attachment) -> bool:
    looks_like_image = item.declared.startswith("image/") or item.content.startswith(_IMAGE_MAGIC)
    return len(item.content) < SMALL_IMAGE and looks_like_image


@dataclass
class Received:
    """Bons prêts à enregistrer pour un e-mail, et la raison d'une ligne sans fichier."""

    prepared: list = field(default_factory=list)
    problem: str = ""


def receive_parts(items: list[Attachment], *, left: float) -> Received:
    """Pièces jointes contrôlées comme un dépôt (services.prepare), 10 au plus (FR-004, FR-005).

    Une ligne sans fichier dit pourquoi aucun bon n'est venu ; à côté de bons créés, seulement
    si un bon possible a été écarté (trop grand, HEIC, plus de 10) : jamais pour une carte de
    visite ou une invitation jointe. ``left`` : secondes restantes de la relève ; les attentes
    et lectures s'y tiennent (un PDF lu trop tard est reçu sans être lu)."""
    end = time.monotonic() + max(0.0, left)
    result = Received()
    dropped: list[str] = []
    seen: set[str] = set()
    for item in items:
        if _is_small_image(item):
            continue  # petites images : logos de signature (FR-005)
        digest = hashlib.sha256(item.content).hexdigest()
        if digest in seen:
            continue  # même fichier joint deux fois au même e-mail : un seul bon
        seen.add(digest)
        if len(result.prepared) >= MAX_FILES:
            result.problem = Problem.TOO_MANY
            return result
        if len(item.content) > MAX_ATTACHMENT_SIZE:
            dropped.append(Problem.TOO_LARGE)
            continue
        if _is_heif(item.content):
            dropped.append(Problem.HEIC)
            continue
        now = time.monotonic()
        remaining = max(0.0, end - now)
        try:
            result.prepared.append(
                services.prepare(
                    ContentFile(item.content, name=item.name),
                    fix_extension=True,
                    read_wait=min(READ_WAIT, remaining),
                    read_deadline=now + min(remaining, READ_WAIT + READ_SECONDS),
                    photo_wait=min(READ_WAIT, remaining),
                )
            )
        except ValidationError as error:
            if getattr(error, "code", None) == photos.BUSY:
                raise Busy from None
            dropped.append(Problem.UNSUPPORTED)
    lost = [reason for reason in dropped if reason in _LOST]
    if lost:
        result.problem = lost[0]
    elif not result.prepared:
        result.problem = dropped[0] if dropped else Problem.NO_ATTACHMENT
    return result


# Dialogue IMAP ---------------------------------------------------------------------------


def _ok(answer) -> list:
    """Réponse contrôlée : « OK » attendu ; NO ou BAD arrêtent la relève (R10)."""
    status, data = answer
    if status != "OK":
        raise Failure(MailboxProblem.OTHER)
    return data or []


def _literals(data: list) -> tuple[bytes, list[bytes]]:
    """FETCH : lignes de réponse (descripteurs) et contenus littéraux."""
    heads, literals = [], []
    for item in data:
        if isinstance(item, tuple) and len(item) == 2:
            heads.append(item[0] if isinstance(item[0], bytes) else b"")
            literals.append(item[1] if isinstance(item[1], bytes) else b"")
        elif isinstance(item, bytes):
            heads.append(item)
    return b" ".join(heads), literals


def imap_date(day) -> str:
    return f"{day.day:02d}-{_MONTHS[day.month - 1]}-{day.year}"


@contextlib.contextmanager
def advisory_lock() -> Iterator[bool]:
    """Verrou de session de PostgreSQL : deux relèves ne se chevauchent jamais (FR-006)."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_ID])
        got = bool(cursor.fetchone()[0])
    try:
        yield got
    finally:
        if got:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK_ID])


def emails_today(now: datetime) -> int:
    start = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        ReceivedOrder.objects.filter(source=Source.EMAIL, received_at__gte=start)
        .values("message_key")
        .distinct()
        .count()
    )


@dataclass
class Counts:
    emails: int = 0
    orders: int = 0
    lines: int = 0
    # Premier e-mail signalé sans être lu (D-553) : le type de l'erreur, jamais son texte, qui
    # peut citer l'e-mail. Du conteneur de la relève, le serveur ne garde que la ligne de résultat.
    error: str = ""

    def text(self) -> str:
        numbers = f"emails={self.emails} bons={self.orders} lignes={self.lines}"
        return f"({self.error}) {numbers}" if self.error else numbers


class Fetcher:
    """Une relève : connexion, lecture seule, nouveaux e-mails (contracts/routes.md)."""

    def __init__(
        self,
        settings: Settings,
        *,
        connect: Callable | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings = settings
        self.connect = connect or imaplib.IMAP4_SSL
        self.clock = clock
        self.counts = Counts()
        # Bons et lignes enregistrés pendant la relève : le bureau en est prévenu une fois, à
        # la fin (D-239), même pour 50 e-mails de la première relève.
        self.received: list[ReceivedOrder] = []
        self.client = None

    def open(self) -> None:
        try:
            self.client = self.connect(
                self.settings.host,
                self.settings.port,
                ssl_context=ssl.create_default_context(),
                timeout=NETWORK_TIMEOUT,
            )
        except ssl.SSLCertVerificationError:
            raise Failure(MailboxProblem.CERTIFICATE) from None
        except OSError, imaplib.IMAP4.error:
            raise Failure(MailboxProblem.CONNECTION) from None
        try:
            _ok(self.login())
        except imaplib.IMAP4.abort:
            raise Failure(MailboxProblem.CONNECTION) from None
        except imaplib.IMAP4.error, Failure, UnicodeError:
            # Jamais le texte du serveur : il peut répéter l'identifiant.
            raise Failure(MailboxProblem.AUTH) from None
        _ok(self.client.select(FOLDER, readonly=True))

    def login(self):
        """LOGIN, qui n'accepte que l'ASCII ; avec un accent dans l'identifiant ou le mot de
        passe, AUTHENTICATE PLAIN (UTF-8)."""
        user, password = self.settings.user, self.settings.password
        if user.isascii() and password.isascii():
            return self.client.login(user, password)
        token = f"\0{user}\0{password}".encode()
        return self.client.authenticate("PLAIN", lambda _challenge: token)

    def close(self) -> None:
        if self.client is not None:
            with contextlib.suppress(Exception):
                self.client.logout()
            self.client = None

    def uidvalidity(self) -> int:
        _, data = self.client.response("UIDVALIDITY")
        try:
            return int((data or [b""])[-1])
        except TypeError, ValueError:
            raise Failure(MailboxProblem.OTHER) from None

    def new_uids(self, state: MailboxState, now: datetime) -> list[int]:
        if state.last_uid:
            data = _ok(self.client.uid("SEARCH", "UID", f"{state.last_uid + 1}:*"))
        else:
            since = timezone.localdate(now) - timedelta(days=FIRST_DAYS)
            data = _ok(self.client.uid("SEARCH", "SINCE", imap_date(since)))
        words = b" ".join(item for item in data if isinstance(item, bytes)).split()
        # « UID n:* » renvoie toujours le dernier e-mail, même déjà relevé.
        return sorted(uid for uid in {int(w) for w in words if w.isdigit()} if uid > state.last_uid)

    def headers(self, uid: int) -> tuple[int, object] | None:
        """Taille et en-têtes gardés (16 ko au plus) ; None si l'e-mail n'existe plus."""
        items = (
            "(RFC822.SIZE BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID)]"
            f"<0.{HEADER_BYTES}>)"
        )
        head, literals = _literals(_ok(self.client.uid("FETCH", str(uid), items)))
        size = _SIZE.search(head)
        if size is None:
            return None
        header = literals[0][:HEADER_BYTES] if literals else b""
        return int(size.group(1)), email.message_from_bytes(header, policy=email.policy.compat32)

    def body(self, uid: int) -> bytes:
        _, literals = _literals(_ok(self.client.uid("FETCH", str(uid), "(BODY.PEEK[])")))
        if not literals:
            raise Failure(MailboxProblem.OTHER)
        return literals[0]

    def handle(self, uid: int, uidvalidity: int, deadline: float) -> None:
        """Lit un e-mail et l'enregistre ; un e-mail déjà reçu ne recrée rien (FR-006).

        ``deadline`` : fin de la relève, selon l'horloge de la relève (``self.clock``)."""
        found = self.headers(uid)
        if found is None:
            return
        size, header = found
        envelope = envelope_of(header, fallback=f"{uidvalidity}:{uid}")
        if ReceivedOrder.objects.filter(message_key=envelope.message_key).exists():
            return
        if size > MAX_MESSAGE:
            self.store(Received(problem=Problem.MESSAGE_TOO_LARGE), envelope)
            return
        raw = self.body(uid)
        if len(raw) > MAX_MESSAGE:
            self.store(Received(problem=Problem.MESSAGE_TOO_LARGE), envelope)
            return
        message = email.message_from_bytes(raw, policy=email.policy.compat32)
        del raw
        left = deadline - self.clock()
        self.store(receive_parts(attachments_of(message), left=left), envelope)

    def gives(self, uid: int) -> bool:
        """Vrai si la boîte donne cet e-mail : son début suffit, rien n'en est gardé."""
        try:
            data = _ok(self.client.uid("FETCH", str(uid), "(BODY.PEEK[]<0.1024>)"))
        except imaplib.IMAP4.abort:
            raise
        except Failure, imaplib.IMAP4.error:
            return False
        return bool(_literals(data)[1])

    def _outage(self, error: Exception, following: int | None) -> bool:
        """Vrai si l'échec vient d'une panne (réseau, boîte, disque, base, serveur occupé) et non
        de l'e-mail. La boîte refuse un e-mail ou les refuse tous ? Le suivant le dit ; sans
        suivant, l'e-mail est relu plus tard : personne n'attend derrière lui."""
        if isinstance(error, (imaplib.IMAP4.abort, OSError, Busy)):
            return True
        if isinstance(error, (Failure, imaplib.IMAP4.error)):
            return following is None or not self.gives(following)
        return isinstance(error, DatabaseError) and not isinstance(error, DataError)

    def take(self, uid: int, uidvalidity: int, deadline: float, following: int | None) -> None:
        """``handle``, sans que cet e-mail retarde les suivants (D-553) : illisible, il devient
        tout de suite une ligne « à lire dans la boîte des bons », et la relève continue. Une
        panne l'arrête au contraire : l'e-mail sera relu, aucun bon n'est perdu."""
        try:
            self.handle(uid, uidvalidity, deadline)
            return
        except Exception as error:  # noqa: BLE001 — tout ce qui vient du contenu est signalé.
            if self._outage(error, following):
                raise
            self.counts.error = self.counts.error or type(error).__name__
        self.unreadable(uid, uidvalidity)

    def store(self, received: Received, envelope: services.Envelope) -> None:
        orders = []
        lines = []
        try:
            with transaction.atomic():
                if received.prepared:
                    orders = services.store(
                        received.prepared, source=Source.EMAIL, envelope=envelope
                    )
                if received.problem:
                    lines.append(services.store_problem(received.problem, envelope=envelope))
        except IntegrityError:
            # Déjà reçu par une autre relève (contrainte unique) : rien n'est recréé.
            self._forget(orders)
            return
        except BaseException:
            self._forget(orders)
            raise
        self.received += orders + lines
        self.counts.emails += 1
        self.counts.orders += len(orders)
        self.counts.lines += 1 if received.problem else 0

    @staticmethod
    def _forget(orders) -> None:
        for order in orders:
            if order.file:
                default_storage.delete(order.file.name)

    def unreadable(self, uid: int, uidvalidity: int) -> None:
        """E-mail illisible, ou troisième essai manqué : une ligne « à lire dans la boîte des
        bons » (R4, D-553)."""
        key = hashlib.sha256(f"uid:{uidvalidity}:{uid}".encode()).hexdigest()
        self.store(Received(problem=Problem.UNREADABLE_MESSAGE), services.Envelope(message_key=key))


def _state() -> MailboxState:
    return MailboxState.objects.get_or_create(id=1)[0]


def _note(state: MailboxState, **values) -> None:
    for name, value in values.items():
        setattr(state, name, value)
    state.save(update_fields=list(values))


def check(settings: Settings, *, connect=None) -> str:
    """Essai de ``fildeau intake-setup`` : connexion et boîte ouverte en lecture seule ;
    rien n'est relevé ni noté."""
    fetcher = Fetcher(settings, connect=connect)
    try:
        fetcher.open()
        fetcher.uidvalidity()
    except Failure as failure:
        return failure.problem
    except imaplib.IMAP4.abort:
        return MailboxProblem.CONNECTION
    except imaplib.IMAP4.error:
        return MailboxProblem.OTHER
    except OSError:
        return MailboxProblem.CONNECTION
    finally:
        fetcher.close()
    return "ok"


def disable() -> None:
    """« fildeau intake-off » : la page des Paramètres dit « pas activée »."""
    _note(_state(), enabled=False)


def fetch(settings: Settings, *, connect=None, clock=time.monotonic) -> tuple[str, Counts]:
    """Une relève complète ; retourne l'état final (« ok », un code de panne ou « busy »)."""
    fetcher = Fetcher(settings, connect=connect, clock=clock)
    with advisory_lock() as got:
        if not got:
            return "busy", fetcher.counts
        state = _state()
        now = timezone.now()
        _note(state, enabled=True, address=settings.address, last_run_at=now)
        try:
            outcome = _run(fetcher, state, now)
        finally:
            fetcher.close()
        if outcome == "ok":
            _note(state, last_success_at=timezone.now(), problem="", problem_since=None)
        else:
            since = state.problem_since if state.problem == outcome else None
            _note(state, problem=outcome, problem_since=since or timezone.now())
        # Une notification pour toute la relève (D-239), même arrêtée en route : les e-mails
        # déjà enregistrés sont à traiter.
        services.announce(fetcher.received)
        return outcome, fetcher.counts


def _run(fetcher: Fetcher, state: MailboxState, now: datetime) -> str:
    deadline = fetcher.clock() + PASS_SECONDS
    try:
        fetcher.open()
        uidvalidity = fetcher.uidvalidity()
        if state.uidvalidity != uidvalidity:
            # Première relève, ou boîte recréée : les 30 derniers jours ; les clés des
            # e-mails déjà reçus évitent tout doublon.
            _note(state, uidvalidity=uidvalidity, last_uid=0, pending_uid=None, pending_tries=0)
        received_today = emails_today(now)
        uids = fetcher.new_uids(state, now)[:PER_PASS]
        for uid, following in pairwise([*uids, None]):
            if fetcher.clock() >= deadline - EMAIL_MARGIN:
                break  # la suite à la relève suivante
            if received_today >= PER_DAY:
                return MailboxProblem.LIMIT
            before = fetcher.counts.emails
            tries = state.pending_tries if state.pending_uid == uid else 0
            if tries >= MAX_TRIES:
                fetcher.unreadable(uid, uidvalidity)
            else:
                # Noté et validé avant la lecture : un processus tué laisse la note (R4).
                _note(state, pending_uid=uid, pending_tries=tries + 1)
                fetcher.take(uid, uidvalidity, deadline, following)
            received_today += fetcher.counts.emails - before
            _note(state, last_uid=uid, pending_uid=None, pending_tries=0)
    except Failure as failure:
        return failure.problem
    except imaplib.IMAP4.abort:
        return MailboxProblem.CONNECTION
    except imaplib.IMAP4.error:
        return MailboxProblem.OTHER
    except OSError:
        # Réseau coupé, délai dépassé ou disque plein : l'e-mail en cours sera relu.
        return MailboxProblem.CONNECTION
    except Busy, DatabaseError:
        return MailboxProblem.OTHER
    except Exception:  # noqa: BLE001 — défaut inattendu hors d'un e-mail : à la relève suivante.
        return MailboxProblem.OTHER
    return "ok"
