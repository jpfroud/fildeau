"""Notifications web : chiffrement (RFC 8291), jeton VAPID (RFC 8292) et contrôle des adresses
des services de notification (research.md R1, R2 ; TM-021).

Pur : ni base ni réseau. La cryptographie est celle de ``cryptography`` ; ce module assemble
seulement les étapes décrites par les RFC, et les valeurs de test de l'annexe A de la RFC 8291
le vérifient octet par octet (tests/notifications/test_webpush.py).
"""

import base64
import hashlib
import hmac
import json
import os
import re
import struct
from datetime import datetime
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# Un seul enregistrement de 4096 octets (RFC 8291, section 4) : nos textes en font moins de 200.
RECORD_SIZE = 4096
TAG_SIZE = 16
MAX_ENDPOINT = 1000
# Services de notification connus (research.md R2) : Chrome, Edge sur Android, Samsung
# Internet et Opera ; Firefox ; Safari et iPhone (Apple ne promet pas un seul hôte) ; Edge sur
# Windows. Un suffixe se compare après un point.
KNOWN_HOSTS = frozenset({"fcm.googleapis.com", "updates.push.services.mozilla.com"})
KNOWN_SUFFIXES = (".push.apple.com", ".notify.windows.com")
HOST = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")
# Jeton VAPID : valable jusqu'au début de l'heure en cours + 12 h (Apple : un jour au plus,
# et pas plus d'un nouveau jeton par heure ; revue technique, R8).
TOKEN_HOURS = 12
POINT_SIZE = 65
AUTH_SIZE = 16


def b64decode(text: str) -> bytes:
    """Base64 « url » sans remplissage (format des navigateurs et des RFC)."""
    text = str(text).strip()
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _hmac(salt: bytes, data: bytes) -> bytes:
    return hmac.new(salt, data, hashlib.sha256).digest()


def public_point(key: ec.EllipticCurvePublicKey) -> bytes:
    """Point P-256 non compressé (65 octets)."""
    return key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


def load_public(point: bytes) -> ec.EllipticCurvePublicKey:
    if len(point) != POINT_SIZE:
        raise ValueError("point P-256 attendu")
    return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)


def load_private(raw: bytes) -> ec.EllipticCurvePrivateKey:
    if len(raw) != 32:
        raise ValueError("clé P-256 attendue")
    return ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())


def private_bytes(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_numbers().private_value.to_bytes(32, "big")


def new_pair() -> tuple[str, str]:
    """Nouvelle paire VAPID : (publique, privée), en base64 « url » (``push_keys``)."""
    key = ec.generate_private_key(ec.SECP256R1())
    return b64encode(public_point(key.public_key())), b64encode(private_bytes(key))


def pair_is_valid(public: str, private: str) -> bool:
    """Vrai si la valeur privée donne bien la valeur publique."""
    try:
        key = load_private(b64decode(private))
    except ValueError:
        return False
    return b64encode(public_point(key.public_key())) == public.strip()


def check_subscription(p256dh: str, auth: str) -> bool:
    """Valeurs d'un abonnement : point P-256 de 65 octets et 16 octets d'authentification."""
    try:
        load_public(b64decode(p256dh))
        return len(b64decode(auth)) == AUTH_SIZE
    except ValueError, TypeError:
        return False


def encrypt(
    payload: bytes,
    p256dh: str,
    auth: str,
    *,
    salt: bytes | None = None,
    server_key: ec.EllipticCurvePrivateKey | None = None,
) -> bytes:
    """Corps chiffré « aes128gcm » (RFC 8291, sections 3 et 4 ; RFC 8188) : en-tête, puis un
    seul enregistrement. ``salt`` et ``server_key`` ne servent qu'aux valeurs de test."""
    ua_public = b64decode(p256dh)
    receiver = load_public(ua_public)
    sender = server_key or ec.generate_private_key(ec.SECP256R1())
    as_public = public_point(sender.public_key())
    shared = sender.exchange(ec.ECDH(), receiver)
    combined = _hmac(b64decode(auth), shared)
    ikm = _hmac(combined, b"WebPush: info\x00" + ua_public + as_public + b"\x01")
    salt = os.urandom(16) if salt is None else salt
    prk = _hmac(salt, ikm)
    cek = _hmac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
    nonce = _hmac(prk, b"Content-Encoding: nonce\x00\x01")[:12]
    if len(payload) + 1 + TAG_SIZE > RECORD_SIZE:
        raise ValueError("texte trop long pour un enregistrement")
    # 0x02 : délimiteur du dernier (et seul) enregistrement, sans remplissage.
    ciphertext = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    header = salt + struct.pack("!IB", RECORD_SIZE, len(as_public)) + as_public
    return header + ciphertext


def audience(endpoint: str) -> str:
    parts = urlsplit(endpoint)
    return f"{parts.scheme}://{parts.hostname}"


def vapid_header(
    endpoint: str, private_key: ec.EllipticCurvePrivateKey, public: str, subject: str, now: datetime
) -> str:
    """En-tête ``Authorization`` (RFC 8292, section 3) : JWT ES256 et clé publique.

    ``exp`` part du début de l'heure en cours et la signature est déterministe (RFC 6979) : le
    même jeton sert une heure entière dans chaque processus, sans cache partagé (R8).
    """
    hour = int(now.timestamp()) // 3600 * 3600
    claims = {"aud": audience(endpoint), "exp": hour + TOKEN_HOURS * 3600, "sub": subject}
    head = b64encode(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64encode(json.dumps(claims, separators=(",", ":"), sort_keys=True).encode())
    signing_input = f"{head}.{body}".encode("ascii")
    der = private_key.sign(signing_input, ec.ECDSA(hashes.SHA256(), deterministic_signing=True))
    r, s = decode_dss_signature(der)
    signature = b64encode(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={head}.{body}.{signature}, k={public}"


def check_endpoint(url) -> bool:
    """Adresse d'un service de notification connu (TM-021, research.md R2) : ``https``, port par
    défaut, sans identifiant ni fragment, 1 000 caractères au plus, hôte de la liste connue.

    Refusée à l'activation, et de nouveau à l'envoi : le serveur n'envoie jamais rien vers une
    adresse interne ou inconnue (SSRF).
    """
    if not isinstance(url, str) or not url or len(url) > MAX_ENDPOINT:
        return False
    if any(char <= " " or char > "~" for char in url):
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = parts.hostname or ""
    if parts.scheme != "https" or port is not None or parts.fragment or parts.netloc != host:
        return False
    if not HOST.fullmatch(host):
        return False
    if host in KNOWN_HOSTS:
        return True
    return any(host.endswith(suffix) for suffix in KNOWN_SUFFIXES)
