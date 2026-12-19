"""Déchiffrement des tests (RFC 8291), écrit à part du code de l'application : ce que fait le
navigateur qui reçoit. Sert à vérifier qu'un envoi ne contient que ce qui est prévu (SC-004).
"""

import hashlib
import hmac

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


def _hkdf_extract(salt: bytes, material: bytes) -> bytes:
    return hmac.new(salt, material, hashlib.sha256).digest()


def _hkdf_expand(prk: bytes, info: bytes, length: int) -> bytes:
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:length]


def point(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def decrypt(body: bytes, receiver: ec.EllipticCurvePrivateKey, shared_secret: bytes) -> bytes:
    """Corps « aes128gcm » d'un seul enregistrement → texte clair, sans son délimiteur."""
    salt, size, id_length = body[:16], int.from_bytes(body[16:20], "big"), body[20]
    sender = body[21 : 21 + id_length]
    record = body[21 + id_length :]
    assert size == 4096
    assert len(record) <= size
    sender_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender)
    ecdh = receiver.exchange(ec.ECDH(), sender_key)
    info = b"WebPush: info\x00" + point(receiver) + sender
    ikm = _hkdf_expand(_hkdf_extract(shared_secret, ecdh), info, 32)
    prk = _hkdf_extract(salt, ikm)
    cek = _hkdf_expand(prk, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf_expand(prk, b"Content-Encoding: nonce\x00", 12)
    plain = AESGCM(cek).decrypt(nonce, record, None).rstrip(b"\x00")
    assert plain.endswith(b"\x02"), "délimiteur du dernier enregistrement attendu"
    return plain[:-1]
