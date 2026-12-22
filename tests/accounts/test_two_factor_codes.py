"""Vérification des codes : périodes, rejeu, codes de secours, limites d'essais (D-163, D-165)."""

import threading
from datetime import timedelta

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts import two_factor, waiting
from apps.accounts.models import RecoveryCode, TwoFactor
from apps.core.models import AuditEntry
from tests.locks import wait_until_a_connection_waits_for_a_lock

TOTP, RECOVERY = two_factor.TOTP, two_factor.RECOVERY
pytestmark = pytest.mark.django_db


def _failures(user) -> int:
    return TwoFactor.objects.get(user=user).failures


# Saisie -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("123456", "123456"),
        (" 123 456 ", "123456"),
        ("12345", None),
        ("1234567", None),
        ("12a456", None),
        ("١٢٣٤٥٦", None),
        ("", None),
        (None, None),
    ],
)
def test_app_code_is_six_ascii_digits(value, expected):
    assert two_factor.normalize_totp(value) == expected


def test_recovery_code_ignores_case_dashes_and_spaces():
    assert two_factor.normalize_recovery_code("abcde-fgh23") == "ABCDEFGH23"
    assert two_factor.normalize_recovery_code(" ABCDE FGH23 ") == "ABCDEFGH23"
    for wrong in ("ABCDE-FGH2", "ABCDE-FGH234", "ABCDE-FGH2O", "ABCDE-FGH21", ""):
        assert two_factor.normalize_recovery_code(wrong) is None


def test_new_recovery_codes_use_the_unambiguous_alphabet(enroll, bureau):
    codes = enroll(bureau).codes
    assert len(codes) == len(set(codes)) == 10
    for code in codes:
        first, second = code.split("-")
        assert len(first) == len(second) == 5
        assert set(first + second) <= set(two_factor.RECOVERY_ALPHABET)
    assert not set("01ILOU") & set(two_factor.RECOVERY_ALPHABET)


# Code de l'application ----------------------------------------------------------------------


def test_previous_and_next_periods_are_accepted(clock, enroll, bureau, direction):
    assert two_factor.check_code(bureau, enroll(bureau).code(-1), TOTP).ok
    assert two_factor.check_code(direction, enroll(direction).code(+1), TOTP).ok


def test_codes_two_periods_away_are_refused(clock, enroll, bureau):
    enrolled = enroll(bureau)
    for steps in (-2, +2):
        assert not two_factor.check_code(bureau, enrolled.code(steps), TOTP).ok
    assert _failures(bureau) == 2


def test_a_period_is_never_accepted_twice(clock, enroll, bureau):
    enrolled = enroll(bureau)
    assert two_factor.check_code(bureau, enrolled.code(), TOTP).ok
    replay = two_factor.check_code(bureau, enrolled.code(), TOTP)
    assert not replay.ok and not replay.throttled
    assert AuditEntry.objects.filter(
        action="auth.2fa_failed", new_value="code déjà utilisé"
    ).exists()


def test_an_older_period_is_refused_after_a_newer_one(clock, enroll, bureau):
    enrolled = enroll(bureau)
    assert two_factor.check_code(bureau, enrolled.code(+1), TOTP).ok
    assert not two_factor.check_code(bureau, enrolled.code(), TOTP).ok


def test_account_without_active_app_never_passes(clock, bureau):
    TwoFactor.objects.create(user=bureau, pending_secret=two_factor._encrypt("A" * 32))
    assert not two_factor.check_code(bureau, "123456", TOTP).ok
    assert not two_factor.check_code(bureau, "ABCDEFGH23", RECOVERY).ok


def test_unreadable_secret_gives_a_message_not_a_failure(settings, clock, enroll, bureau):
    enrolled = enroll(bureau)
    settings.SECRET_KEY = "une-autre-cle-de-test-" + "c" * 40
    result = two_factor.check_code(bureau, enrolled.code(), TOTP)
    assert result.unreadable and not result.ok
    assert _failures(bureau) == 0
    assert AuditEntry.objects.filter(
        action="auth.2fa_failed", new_value="application illisible"
    ).exists()


# Codes de secours ---------------------------------------------------------------------------


def test_recovery_code_works_once_and_counts_what_is_left(enroll, bureau):
    code = two_factor.normalize_recovery_code(enroll(bureau).codes[3])
    first = two_factor.check_code(bureau, code, RECOVERY)
    assert first.ok and first.codes_left == 9
    assert not two_factor.check_code(bureau, code, RECOVERY).ok
    assert RecoveryCode.objects.filter(user=bureau, used_at__isnull=True).count() == 9
    used = AuditEntry.objects.get(action="auth.2fa_recovery_used")
    assert used.new_value == "9"


def test_recovery_code_of_another_account_is_refused(enroll, bureau, direction):
    enroll(bureau)
    other = two_factor.normalize_recovery_code(enroll(direction).codes[0])
    assert not two_factor.check_code(bureau, other, RECOVERY).ok
    assert two_factor.check_code(direction, other, RECOVERY).ok


# Limites d'essais ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("failures", "wait"),
    [
        (4, None),
        (5, timedelta(minutes=15)),
        (6, timedelta(minutes=30)),
        (8, timedelta(hours=2)),
        (11, timedelta(hours=16)),
        (12, timedelta(hours=24)),
        (40, timedelta(hours=24)),
        (30000, timedelta(hours=24)),
    ],
)
def test_wait_doubles_after_five_wrong_tries_up_to_a_day(failures, wait):
    """Même règle pour les codes et pour le mot de passe actuel (D-165, D-555)."""
    last = timezone.now()
    expected = None if wait is None else last + wait
    assert waiting.wait_until(failures, last) == expected


def test_fifth_wrong_code_starts_the_wait_and_a_right_code_is_then_not_examined(
    clock, enroll, bureau
):
    enrolled = enroll(bureau)
    for attempt in range(1, 6):
        result = two_factor.check_code(bureau, "000000", TOTP)
        assert not result.ok
        assert (result.retry_at is None) is (attempt < 5)
    blocked = two_factor.check_code(bureau, enrolled.code(), TOTP)
    assert blocked.throttled and not blocked.ok
    record = TwoFactor.objects.get(user=bureau)
    assert record.last_step == 0 and record.failures == 5
    assert AuditEntry.objects.filter(action="auth.2fa_throttled").count() == 1
    # Attente écoulée : le code juste passe et remet le compteur à zéro.
    TwoFactor.objects.filter(user=bureau).update(
        last_failure_at=timezone.now() - timedelta(minutes=16)
    )
    assert two_factor.check_code(bureau, enrolled.code(), TOTP).ok
    assert _failures(bureau) == 0


def test_wrong_recovery_codes_count_like_wrong_app_codes(enroll, bureau):
    enroll(bureau)
    for _ in range(5):
        assert not two_factor.check_code(bureau, "ABCDEFGH23", RECOVERY).ok
    assert two_factor.check_code(bureau, "ABCDEFGH23", RECOVERY).throttled


def test_wait_counts_per_account_not_per_device(clock, enroll, bureau, direction):
    enroll(bureau)
    other = enroll(direction)
    for _ in range(5):
        two_factor.check_code(bureau, "000000", TOTP)
    assert two_factor.check_code(direction, other.code(), TOTP).ok


# Concurrence --------------------------------------------------------------------------------


def _race(first, second):
    """``first`` garde sa transaction ouverte jusqu'à ce que ``second`` attende un verrou."""
    inside, release = threading.Event(), threading.Event()
    outcomes, errors = {}, []

    def run(name, action, hold):
        try:
            with transaction.atomic():
                outcomes[name] = action()
                if hold:
                    inside.set()
                    release.wait(timeout=10)
        except Exception as error:  # remonté par l'assertion ci-dessous
            errors.append(error)
        finally:
            connection.close()

    holder = threading.Thread(target=run, args=("first", first, True))
    holder.start()
    assert inside.wait(timeout=10)
    latecomer = threading.Thread(target=run, args=("second", second, False))
    latecomer.start()
    wait_until_a_connection_waits_for_a_lock()
    release.set()
    for thread in (holder, latecomer):
        thread.join(timeout=30)
    assert errors == []
    return outcomes


@pytest.mark.django_db(transaction=True)
def test_one_recovery_code_sent_twice_at_once_passes_once(enroll, bureau):
    code = two_factor.normalize_recovery_code(enroll(bureau).codes[0])
    outcomes = _race(
        lambda: two_factor.check_code(bureau, code, RECOVERY).ok,
        lambda: two_factor.check_code(bureau, code, RECOVERY).ok,
    )
    assert outcomes == {"first": True, "second": False}
    assert RecoveryCode.objects.filter(user=bureau, used_at__isnull=False).count() == 1


@pytest.mark.django_db(transaction=True)
def test_one_app_code_sent_twice_at_once_passes_once(clock, enroll, bureau):
    code = enroll(bureau).code()
    outcomes = _race(
        lambda: two_factor.check_code(bureau, code, TOTP).ok,
        lambda: two_factor.check_code(bureau, code, TOTP).ok,
    )
    assert outcomes == {"first": True, "second": False}


@pytest.mark.django_db(transaction=True)
def test_two_tabs_making_new_codes_at_once_leave_ten_codes(enroll, bureau):
    enroll(bureau)
    outcomes = _race(
        lambda: two_factor.new_recovery_codes(bureau),
        lambda: two_factor.new_recovery_codes(bureau),
    )
    assert RecoveryCode.objects.filter(user=bureau).count() == 10
    last = {two_factor.normalize_recovery_code(code) for code in outcomes["second"]}
    assert all(two_factor.check_code(bureau, code, RECOVERY).ok for code in sorted(last)[:2])
