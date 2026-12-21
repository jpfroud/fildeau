"""Scellement partagé (`core.sealing`) : double authentification et jetons de bexio (RV6, D-161)."""

import pytest

from apps.accounts import two_factor
from apps.core import sealing

# Clé fictive, propre à ces tests.
FIXED = "cle-de-test-du-scellement-" + "c" * 40
OTHER = "autre-cle-de-test-du-scellement-" + "d" * 40
PLAIN = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
# Texte chiffré par le code de la double authentification d'avant le scellement partagé,
# avec la clé FIXED : il doit toujours se lire, sinon chaque compte perdrait son secret.
PINNED = (
    "gAAAAABrKbNhrsgUCPtwBDXWCDR3m8o2aY8xYlTrf6uL7rFl3gBYcqn8CTrn07-zknQx8XbYl03bnoXJy"
    "PoxK_wXQdmyEiH68jt82qll00weXzOqklkLfZbpm2JZINY0Vq3jfJaSN5Vi"
)
LABEL = b"fildeau/tests/sealing/v1"


@pytest.fixture
def fixed_key(settings):
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = FIXED, []
    return settings


def test_two_factor_secret_sealed_before_the_change_still_reads(fixed_key):
    assert two_factor._decrypt(PINNED) == (PLAIN, False)
    assert sealing.unseal(two_factor._TOTP_INFO, PINNED) == (PLAIN, False)


def test_two_factor_keeps_its_label_and_shares_the_sealing(fixed_key):
    token = two_factor._encrypt(PLAIN)
    assert sealing.unseal(two_factor._TOTP_INFO, token) == (PLAIN, False)
    assert two_factor.Unreadable is sealing.Unreadable


def test_seal_then_unseal_gives_the_text_back(fixed_key):
    token = sealing.seal(LABEL, PLAIN)
    assert PLAIN not in token
    assert sealing.seal(LABEL, PLAIN) != token  # vecteur aléatoire à chaque fois
    assert sealing.unseal(LABEL, token) == (PLAIN, False)


def test_fallback_key_reads_and_says_stale(settings):
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = OTHER, []
    token = sealing.seal(LABEL, PLAIN)
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = FIXED, [OTHER]
    assert sealing.unseal(LABEL, token) == (PLAIN, True)


def test_unknown_key_damaged_or_empty_value_is_unreadable(settings):
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = OTHER, []
    token = sealing.seal(LABEL, PLAIN)
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = FIXED, []
    for value in (token, "pas-un-jeton", ""):
        with pytest.raises(sealing.Unreadable):
            sealing.unseal(LABEL, value)


def test_two_labels_never_read_each_other(fixed_key):
    token = sealing.seal(LABEL, PLAIN)
    with pytest.raises(sealing.Unreadable):
        sealing.unseal(two_factor._TOTP_INFO, token)
    with pytest.raises(sealing.Unreadable):
        sealing.unseal(LABEL, PINNED)
