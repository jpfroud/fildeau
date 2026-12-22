"""Attente après des essais faux, par compte (D-165, D-555).

Cinq essais faux sont libres ; ensuite 15 minutes d'attente, doublées à chaque nouvel essai faux,
24 heures au plus. Pendant l'attente, un essai est refusé sans être examiné et ne la prolonge
pas ; un essai juste remet le compteur à zéro. Même règle pour les codes de la double
authentification (``two_factor``) et pour le mot de passe actuel, demandé pour le changer
(``check_current_password``) : chacun a son compteur, l'un ne fait jamais attendre l'autre.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from apps.core.audit import record

from .models import User

FREE_FAILURES = 5
FIRST_WAIT = timedelta(minutes=15)
MAX_WAIT = timedelta(hours=24)
# Au-delà de 2^7 × 15 minutes, le plafond s'applique déjà.
_MAX_DOUBLINGS = 7
_MAX_FAILURES = 30000

_TRIES = ("password_failures", "last_password_failure_at")


def wait_until(failures: int, last_failure_at: datetime | None) -> datetime | None:
    """Fin de l'attente après ``failures`` essais faux de suite ; ``None`` sans attente."""
    if failures < FREE_FAILURES or last_failure_at is None:
        return None
    doublings = min(failures - FREE_FAILURES, _MAX_DOUBLINGS)
    return last_failure_at + min(FIRST_WAIT * 2**doublings, MAX_WAIT)


def one_more(failures: int) -> int:
    """Compteur après un essai faux de plus."""
    return min(failures + 1, _MAX_FAILURES)


@dataclass(frozen=True)
class PasswordCheck:
    """``throttled`` : refusé sans examen ; ``retry_at`` : fin de l'attente en cours."""

    ok: bool
    retry_at: datetime | None = None
    throttled: bool = False


@sensitive_variables()
def check_current_password(user, password: str) -> PasswordCheck:
    """Mot de passe actuel d'une personne connectée, sur la ligne verrouillée de son compte :
    des essais simultanés passent l'un après l'autre et comptent tous. Au journal comme un code
    faux ou refusé."""
    now = timezone.now()
    with transaction.atomic():
        user.refresh_from_db(
            fields=["password", *_TRIES],
            from_queryset=User.objects.select_for_update(no_key=True),
        )
        end = wait_until(user.password_failures, user.last_password_failure_at)
        if end is not None and now < end:
            record(
                "auth.current_password_throttled",
                object_type="account",
                object_id=user.pk,
                new_value=end.isoformat(),
            )
            return PasswordCheck(False, retry_at=end, throttled=True)
        if user.check_password(password):
            if user.password_failures:
                user.password_failures = 0
                user.last_password_failure_at = None
                user.save(update_fields=_TRIES)
            return PasswordCheck(True)
        user.password_failures = one_more(user.password_failures)
        user.last_password_failure_at = now
        user.save(update_fields=_TRIES)
        record("auth.current_password_failed", object_type="account", object_id=user.pk)
        return PasswordCheck(False, retry_at=wait_until(user.password_failures, now))
