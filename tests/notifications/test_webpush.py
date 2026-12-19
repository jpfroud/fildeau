"""Chiffrement, jeton et adresses des notifications web (spec 004, T004 ; research.md R1 à R3).

Les valeurs de l'annexe A de la RFC 8291 vérifient le chiffrement octet par octet ; le
déchiffrement des tests (``tests/notifications/crypto.py``) est écrit à part de l'application.
"""

import json
from collections import namedtuple
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from apps.notifications import webpush
from tests.notifications import crypto

# RFC 8291, annexe A : valeurs publiées pour vérifier une mise en œuvre. Les noms des champs
# sont à part des valeurs (aucun nom de secret devant une valeur : analyse des secrets).
Example = namedtuple(
    "Example",
    "sender_public sender_private receiver_public receiver_private shared salt plain head body",
)
RFC8291 = Example(
    "BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8",
    "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw",
    "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
    "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94",
    "BTBZMqHH6r4Tts7J_aSIgg",
    "DGv6ra1nlYgDCS1FRnbzlw",
    "When I grow up, I want to be a watermelon",
    "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8",
    "8pfeW0KbunFT06SuDKoJH9Ql87S1QUrdirN6GcG7sFz1y1sqLgVi1VhjVkHsUoEsbI_0LpXMuGvnzQ",
)
SUBJECT = "https://fildeau.example.test"
ENDPOINT = "https://fcm.googleapis.com/fcm/send/appareil-fictif"


def _rfc_sender():
    return webpush.load_private(webpush.b64decode(RFC8291.sender_private))


def _rfc_receiver():
    return webpush.load_private(webpush.b64decode(RFC8291.receiver_private))


# Chiffrement (RFC 8291) ----------------------------------------------------------------------


def test_rfc_values_are_consistent():
    """Les paires de l'exemple se retrouvent : la valeur privée donne la valeur publique."""
    assert webpush.b64encode(webpush.public_point(_rfc_sender().public_key())) == (
        RFC8291.sender_public
    )
    assert webpush.b64encode(crypto.point(_rfc_receiver())) == RFC8291.receiver_public


def test_encrypt_gives_the_rfc_8291_example_byte_for_byte():
    body = webpush.encrypt(
        RFC8291.plain.encode(),
        RFC8291.receiver_public,
        RFC8291.shared,
        salt=webpush.b64decode(RFC8291.salt),
        server_key=_rfc_sender(),
    )
    head = webpush.b64decode(RFC8291.head)
    assert len(head) == 86
    assert body[:86] == head
    assert body[86:] == webpush.b64decode(RFC8291.body)


def test_the_receiver_reads_the_text_back():
    text = "Urgence n° 2026-0001".encode()
    body = webpush.encrypt(text, RFC8291.receiver_public, RFC8291.shared)
    assert crypto.decrypt(body, _rfc_receiver(), webpush.b64decode(RFC8291.shared)) == text


def test_each_message_has_its_own_salt_and_sender_key():
    first = webpush.encrypt(b"x", RFC8291.receiver_public, RFC8291.shared)
    second = webpush.encrypt(b"x", RFC8291.receiver_public, RFC8291.shared)
    assert first[:16] != second[:16]
    assert first[21:86] != second[21:86]


def test_one_record_at_most():
    longest = b"x" * (webpush.RECORD_SIZE - 1 - webpush.TAG_SIZE)
    assert webpush.encrypt(longest, RFC8291.receiver_public, RFC8291.shared)
    with pytest.raises(ValueError, match="trop long"):
        webpush.encrypt(longest + b"x", RFC8291.receiver_public, RFC8291.shared)


# Clés du serveur et de l'abonnement -----------------------------------------------------------


def test_new_pair_is_a_valid_pair_each_time_different():
    public, private = webpush.new_pair()
    other_public, other_private = webpush.new_pair()
    assert webpush.pair_is_valid(public, private)
    assert webpush.pair_is_valid(other_public, other_private)
    assert private != other_private
    assert not webpush.pair_is_valid(other_public, private)


@pytest.mark.parametrize("private", ["", "AAAA", "pas une clé", "*" * 43])
def test_a_broken_private_value_is_not_a_pair(private):
    public, _ = webpush.new_pair()
    assert not webpush.pair_is_valid(public, private)


def test_subscription_values_are_checked():
    assert webpush.check_subscription(RFC8291.receiver_public, RFC8291.shared)
    assert not webpush.check_subscription(RFC8291.receiver_public, RFC8291.salt + "AA")
    assert not webpush.check_subscription(RFC8291.shared, RFC8291.shared)
    assert not webpush.check_subscription("", RFC8291.shared)
    assert not webpush.check_subscription("B" + "A" * 86, RFC8291.shared)


# Jeton VAPID (RFC 8292, R8) ---------------------------------------------------------------------


PAIR = webpush.new_pair()


def _header(now, *, endpoint=ENDPOINT):
    public, private = PAIR
    key = webpush.load_private(webpush.b64decode(private))
    return webpush.vapid_header(endpoint, key, public, SUBJECT, now)


def _token(value):
    assert value.startswith("vapid t=")
    token, k = value.removeprefix("vapid t=").split(", k=")
    return token, k


def test_vapid_token_is_signed_for_the_service_until_twelve_hours_after_the_hour():
    now = datetime(2026, 12, 18, 14, 25, 7, tzinfo=UTC)
    token, k = _token(_header(now))
    assert k == PAIR[0]
    head, body, signature = token.split(".")
    assert json.loads(webpush.b64decode(head)) == {"typ": "JWT", "alg": "ES256"}
    hour = datetime(2026, 12, 18, 14, tzinfo=UTC)
    assert json.loads(webpush.b64decode(body)) == {
        "aud": "https://fcm.googleapis.com",
        "exp": int((hour + timedelta(hours=12)).timestamp()),
        "sub": SUBJECT,
    }
    raw = webpush.b64decode(signature)
    assert len(raw) == 64
    der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    server = webpush.load_public(webpush.b64decode(PAIR[0]))
    server.verify(der, f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
    with pytest.raises(InvalidSignature):
        server.verify(der, f"{head}.{body}x".encode(), ec.ECDSA(hashes.SHA256()))


def test_same_token_during_the_hour_and_a_new_one_the_next_hour():
    first = _header(datetime(2026, 12, 18, 14, 0, 0, tzinfo=UTC))
    assert _header(datetime(2026, 12, 18, 14, 59, 59, tzinfo=UTC)) == first
    assert _header(datetime(2026, 12, 18, 15, 0, 0, tzinfo=UTC)) != first


def test_audience_is_the_origin_of_each_service():
    token, _ = _token(
        _header(datetime(2026, 12, 18, 14, tzinfo=UTC), endpoint="https://web.push.apple.com/x")
    )
    assert json.loads(webpush.b64decode(token.split(".")[1]))["aud"] == (
        "https://web.push.apple.com"
    )


# Adresses des services de notification (R3, TM-021) ---------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        ENDPOINT,
        "https://updates.push.services.mozilla.com/wpush/v2/abonnement-fictif",
        "https://web.push.apple.com/abonnement-fictif",
        "https://wns2-par02p.notify.windows.com/w/?id=fictif",
    ],
)
def test_known_services_are_accepted(url):
    assert webpush.check_endpoint(url)


@pytest.mark.parametrize(
    "url",
    [
        "",
        None,
        42,
        "http://fcm.googleapis.com/fcm/send/x",
        "https://192.0.2.10/push",
        "https://[::1]/push",
        "https://localhost/push",
        "https://fcm.googleapis.com:443/fcm/send/x",
        "https://fcm.googleapis.com:8443/fcm/send/x",
        "https://fictif@fcm.googleapis.com/fcm/send/x",
        "https://fcm.googleapis.com/fcm/send/x#ancre",
        "https://fcm.googleapis.com./fcm/send/x",
        "https://FCM.googleapis.com/fcm/send/x",
        "https://fcm.googleapis.com/fcm/send/x y",
        "https://fcm.googleapis.com/fcm/send/é",
        "https://example.com/push",
        "https://push.apple.com/x",
        "https://evil-push.apple.com/x",
        "https://push.apple.com.example.net/x",
        "https://notify.windows.com.example.net/x",
        "https://fcm.googleapis.com/" + "a" * 1000,
    ],
)
def test_other_addresses_are_refused(url):
    assert not webpush.check_endpoint(url)
