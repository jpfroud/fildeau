"""Secrets chiffrés et codes de secours en empreintes ; changement de clé (D-161)."""

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts import two_factor
from apps.accounts.models import RecoveryCode, TwoFactor

# Clés fictives, propres aux tests.
OLD_KEY = "ancienne-cle-de-test-" + "a" * 40
NEW_KEY = "nouvelle-cle-de-test-" + "b" * 40
SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"


def test_secret_is_stored_encrypted_and_reads_back():
    token = two_factor._encrypt(SECRET)
    assert SECRET not in token
    assert two_factor._encrypt(SECRET) != token  # vecteur aléatoire à chaque chiffrement
    assert two_factor._decrypt(token) == (SECRET, False)


def test_keys_are_derived_with_their_own_labels(settings):
    totp_key = two_factor._derive(settings.SECRET_KEY, two_factor._TOTP_INFO)
    recovery_key = two_factor._derive(settings.SECRET_KEY, two_factor._RECOVERY_INFO)
    assert len(totp_key) == len(recovery_key) == 32
    assert totp_key != recovery_key
    assert settings.SECRET_KEY.encode()[:32] not in (totp_key, recovery_key)


def test_old_key_kept_in_fallbacks_still_reads_and_asks_for_reencryption(settings):
    settings.SECRET_KEY = OLD_KEY
    token = two_factor._encrypt(SECRET)
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = NEW_KEY, [OLD_KEY]
    assert two_factor._decrypt(token) == (SECRET, True)


def test_unknown_key_or_damaged_value_is_unreadable_never_an_error(settings):
    settings.SECRET_KEY = OLD_KEY
    token = two_factor._encrypt(SECRET)
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = NEW_KEY, []
    for value in (token, "pas-un-jeton", ""):
        with pytest.raises(two_factor.Unreadable):
            two_factor._decrypt(value)


def test_recovery_codes_are_kept_as_salted_digests_only(enroll, bureau):
    enrolled = enroll(bureau)
    rows = list(RecoveryCode.objects.filter(user=bureau))
    assert len(rows) == len(enrolled.codes) == 10
    plain = {code.replace("-", "") for code in enrolled.codes}
    assert len(plain) == 10
    for row in rows:
        assert len(row.digest) == 64
        assert not any(code in row.digest or code in row.salt for code in plain)
    assert len({row.salt for row in rows}) == 10


def test_recovery_code_made_before_a_key_change_works_while_the_old_key_is_kept(
    settings, enroll, bureau
):
    settings.SECRET_KEY = OLD_KEY
    enrolled = enroll(bureau)
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = NEW_KEY, [OLD_KEY]
    code = two_factor.normalize_recovery_code(enrolled.codes[0])
    assert two_factor.check_code(bureau, code, two_factor.RECOVERY).ok


def test_rekey_command_moves_every_secret_to_the_current_key(
    settings, enroll, bureau, technicien, capsys
):
    settings.SECRET_KEY = OLD_KEY
    enroll(bureau)
    TwoFactor.objects.create(user=technicien, pending_secret=two_factor._encrypt(SECRET))
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = NEW_KEY, [OLD_KEY]
    call_command("rekey_two_factor")
    settings.SECRET_KEY_FALLBACKS = []
    tokens = [
        token
        for record in TwoFactor.objects.all()
        for token in (record.secret, record.pending_secret)
        if token
    ]
    assert len(tokens) == 2
    assert all(two_factor._decrypt(token)[1] is False for token in tokens)
    out = capsys.readouterr().out
    assert "Comptes rechiffrés : 2." in out
    assert SECRET[:8] not in out


def test_rekey_names_the_accounts_it_cannot_read(settings, enroll, bureau, technicien):
    settings.SECRET_KEY = OLD_KEY
    enroll(bureau)
    TwoFactor.objects.create(user=technicien, pending_secret=two_factor._encrypt(SECRET))
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = NEW_KEY, []
    with pytest.raises(CommandError, match="bureau.test"):
        call_command("rekey_two_factor")
    # Une activation en attente illisible est simplement oubliée.
    assert TwoFactor.objects.get(user=technicien).pending_secret == ""
