"""Boîte IMAP simulée sur 127.0.0.1, sans TLS, pour les tests de la relève (spec 009, T013).

Un vrai ``imaplib.IMAP4`` y parle : les réponses ont la forme de celles d'un serveur (littéraux,
codes entre crochets, réponses non étiquetées), ce que des objets simulés ne prouveraient pas.
Identifiants et e-mails fictifs ; chaque commande reçue est notée pour vérifier que la relève
reste en lecture seule (EXAMINE, BODY.PEEK, jamais STORE, COPY, MOVE ni EXPUNGE).
"""

import base64
import imaplib
import re
import socket
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field

USER = "bons@entreprise-fictive.test"
# Mot de passe fictif de la boîte simulée (aucun service réel).
PASSWORD = "essai-sans-valeur"  # noqa: S105  # nosec B105
UIDVALIDITY = 1_700_000_000
KEPT_HEADERS = (b"from", b"subject", b"date", b"message-id")

_COMMAND = re.compile(rb"^(\S+) (\S+)(?: (.*))?$")
_SEQUENCE = re.compile(r"^(\d+)(?::(\d+|\*))?$")


@dataclass
class Mailbox:
    """E-mails par UID, et comportements à simuler pour un UID ou pour la connexion."""

    messages: dict[int, bytes] = field(default_factory=dict)
    uidvalidity: int = UIDVALIDITY
    password: str = PASSWORD
    # UID dont la lecture répond NO, ou ferme la connexion.
    refuse_fetch: set[int] = field(default_factory=set)
    drop_fetch: set[int] = field(default_factory=set)
    # Taille annoncée (RFC822.SIZE) différente de la taille réelle, par UID.
    announced: dict[int, int] = field(default_factory=dict)
    commands: list[str] = field(default_factory=list)

    def add(self, raw: bytes, uid: int | None = None) -> int:
        uid = uid or (max(self.messages, default=0) + 1)
        self.messages[uid] = raw
        return uid


def _unquote(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        return text[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return text


def _kept_header(raw: bytes) -> bytes:
    """Les seuls en-têtes demandés (HEADER.FIELDS), lignes repliées comprises."""
    header = raw.split(b"\r\n\r\n", 1)[0]
    kept, keep = [], False
    for line in header.split(b"\r\n"):
        if line[:1] in (b" ", b"\t"):
            if keep:
                kept.append(line)
            continue
        keep = line.split(b":", 1)[0].strip().lower() in KEPT_HEADERS
        if keep:
            kept.append(line)
    return b"".join(line + b"\r\n" for line in kept) + b"\r\n"


def _select(sequence: str, uids: list[int]) -> list[int]:
    match = _SEQUENCE.match(sequence.strip())
    if match is None:
        return []
    start = int(match.group(1))
    if match.group(2) is None:
        return [uid for uid in uids if uid == start]
    if match.group(2) == "*":
        # Comme un vrai serveur : « n:* » donne au moins le dernier UID, même plus petit que n.
        return [uid for uid in uids if uid >= start] or uids[-1:]
    low, high = sorted((start, int(match.group(2))))
    return [uid for uid in uids if low <= uid <= high]


class _Session(threading.Thread):
    def __init__(self, connection: socket.socket, mailbox: Mailbox) -> None:
        super().__init__(daemon=True)
        self.connection = connection
        self.mailbox = mailbox
        self.reader = connection.makefile("rb")

    def send(self, data: bytes) -> None:
        self.connection.sendall(data)

    def line(self, text: str) -> None:
        self.send(text.encode() + b"\r\n")

    def run(self) -> None:
        try:
            self.line("* OK [CAPABILITY IMAP4rev1 AUTH=PLAIN] boite simulee prete")
            while raw := self.reader.readline():
                match = _COMMAND.match(raw.rstrip(b"\r\n"))
                if match is None:
                    self.line("* BAD commande illisible")
                    continue
                tag, name, args = (part.decode() if part else "" for part in match.groups())
                self.mailbox.commands.append(f"{name.upper()} {args}".strip())
                if not self.handle(tag, name.upper(), args):
                    break
        except OSError:
            pass
        finally:
            self.connection.close()

    def accepted(self, tag: str, ok: bool) -> None:
        self.line(f"{tag} OK connecte" if ok else f"{tag} NO [AUTHENTICATIONFAILED] refuse")

    def handle(self, tag: str, name: str, args: str) -> bool:
        if name == "CAPABILITY":
            self.line("* CAPABILITY IMAP4rev1 AUTH=PLAIN")
            self.line(f"{tag} OK CAPABILITY termine")
        elif name == "LOGIN":
            user, _, password = args.partition(" ")
            self.accepted(tag, user == USER and _unquote(password) == self.mailbox.password)
        elif name == "AUTHENTICATE":
            self.line("+ ")
            parts = base64.b64decode(self.reader.readline().strip() or b"=").split(b"\0")
            ok = len(parts) == 3 and parts[1:] == [USER.encode(), self.mailbox.password.encode()]
            self.accepted(tag, ok)
        elif name in ("SELECT", "EXAMINE"):
            mode = "READ-ONLY" if name == "EXAMINE" else "READ-WRITE"
            self.line(f"* {len(self.mailbox.messages)} EXISTS")
            self.line(f"* OK [UIDVALIDITY {self.mailbox.uidvalidity}] UID valables")
            self.line(f"{tag} OK [{mode}] boite ouverte")
        elif name == "UID":
            return self.uid(tag, args)
        elif name == "LOGOUT":
            self.line("* BYE au revoir")
            self.line(f"{tag} OK LOGOUT termine")
            return False
        else:
            self.line(f"{tag} BAD commande non simulee")
        return True

    def uid(self, tag: str, args: str) -> bool:
        command, _, rest = args.partition(" ")
        uids = sorted(self.mailbox.messages)
        if command.upper() == "SEARCH":
            found = _select(rest[4:], uids) if rest.upper().startswith("UID ") else uids
            self.line("* SEARCH" + "".join(f" {uid}" for uid in found))
            self.line(f"{tag} OK SEARCH termine")
            return True
        if command.upper() != "FETCH":
            self.line(f"{tag} BAD commande UID non simulee")
            return True
        sequence, _, items = rest.partition(" ")
        for uid in _select(sequence, uids):
            if uid in self.mailbox.drop_fetch:
                return False  # connexion coupée au milieu de la lecture
            if uid in self.mailbox.refuse_fetch:
                self.line(f"{tag} NO lecture impossible")
                return True
            raw = self.mailbox.messages[uid]
            number = uids.index(uid) + 1
            if "BODY.PEEK[]" in items:
                head = f"* {number} FETCH (UID {uid} BODY[] {{{len(raw)}}}"
                self.send(head.encode() + b"\r\n" + raw + b")\r\n")
                continue
            kept = _kept_header(raw)
            size = self.mailbox.announced.get(uid, len(raw))
            head = (
                f"* {number} FETCH (UID {uid} RFC822.SIZE {size} "
                f"BODY[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID)]<0> {{{len(kept)}}}"
            )
            self.send(head.encode() + b"\r\n" + kept + b")\r\n")
        self.line(f"{tag} OK FETCH termine")
        return True


@contextmanager
def serve(mailbox: Mailbox):
    """Boîte simulée à l'écoute ; renvoie la fonction de connexion à passer à la relève."""
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(0.2)
    port = listener.getsockname()[1]
    stop = threading.Event()

    def accept() -> None:
        while not stop.is_set():
            try:
                connection, _ = listener.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            connection.settimeout(10)
            _Session(connection, mailbox).start()

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()

    def connect(host, port_, *, ssl_context=None, timeout=None):
        # Même signature qu'IMAP4_SSL : la relève vérifie certificat et nom du serveur.
        assert ssl_context is not None and ssl_context.check_hostname
        assert ssl_context.verify_mode.name == "CERT_REQUIRED"
        return imaplib.IMAP4("127.0.0.1", port, timeout=timeout)

    try:
        yield connect
    finally:
        stop.set()
        listener.close()
        thread.join(timeout=2)
