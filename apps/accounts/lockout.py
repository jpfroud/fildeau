"""Blocage de la connexion : jusqu'à quand, et ce qui l'efface (recette R58-1, D-712 et D-713).

Trois limites comptent les mêmes échecs, ceux des 15 dernières minutes (table de django-axes) : un
compte depuis une adresse (5, django-axes), un compte depuis toutes les adresses (10) et une
adresse pour tous les comptes (30, ``limits``). Chacune finit quand assez d'échecs ont plus de
15 minutes. Un essai refusé n'est pas un échec de plus : il ne repousse pas la fin.

Un mot de passe donné par la Direction ou le bureau, ou « Débloquer », efface les échecs notés pour
ce compte, d'où qu'ils viennent ; ceux des autres comptes restent, donc la limite d'une adresse
aussi. Ce module ne lit que la table d'axes : ``models`` peut s'en servir.
"""

from collections import defaultdict
from datetime import datetime, timedelta

from axes.models import AccessAttempt
from django.conf import settings
from django.utils import timezone

from apps.core.audit import record

RELEASED = "Connexion débloquée : la personne peut réessayer tout de suite."
NOT_BLOCKED = "Cette connexion n'est plus bloquée."


def _recent(*fields: str, **criteria):
    """Échecs encore comptés, du plus récent au plus ancien : (moment, nombre, …)."""
    since = timezone.now() - settings.AXES_COOLOFF_TIME
    failures = AccessAttempt.objects.filter(attempt_time__gt=since, **criteria)
    return failures.order_by("-attempt_time").values_list(
        "attempt_time", "failures_since_start", *fields
    )


def _end(failures, limit: int) -> datetime | None:
    """Fin du blocage, à la minute suivante pour qu'un essai passe à l'heure dite ; ``None`` sous
    la limite. L'échec qui la fait atteindre, en remontant, est celui dont la sortie la libère."""
    counted = 0
    for at, number, *_ in failures:
        counted += number
        if counted >= limit:
            end = at + settings.AXES_COOLOFF_TIME
            minute = end.replace(second=0, microsecond=0)
            return minute if minute == end else minute + timedelta(minutes=1)
    return None


def _latest(*ends: datetime | None) -> datetime | None:
    return max((end for end in ends if end is not None), default=None)


def of_attempt(username: str, address: str, *, known_device: bool) -> datetime | None:
    """Heure où un essai de ce compte depuis cette adresse passera ; ``None`` s'il passe déjà. Un
    appareil connu du compte n'a que la limite de django-axes (T111)."""
    pair = _end(_recent(username=username, ip_address=address), settings.AXES_FAILURE_LIMIT)
    if known_device:
        return pair
    return _latest(
        pair,
        _end(_recent(username=username), settings.LOGIN_FAILURES_PER_ACCOUNT),
        _end(_recent(ip_address=address), settings.LOGIN_FAILURES_PER_ADDRESS) if address else None,
    )


def of_account(username: str) -> datetime | None:
    """Fin du blocage d'un compte, d'où que viennent les essais (« Compte et accès »). La limite
    d'une adresse n'en est pas un : elle ne vise aucun compte."""
    failures = list(_recent("ip_address", username=username))
    by_address = defaultdict(list)
    for failure in failures:
        by_address[failure[2]].append(failure)
    return _latest(
        _end(failures, settings.LOGIN_FAILURES_PER_ACCOUNT),
        *(_end(rows, settings.AXES_FAILURE_LIMIT) for rows in by_address.values()),
    )


def forget(username: str) -> None:
    """Efface les échecs notés pour ce compte, de toutes les adresses."""
    AccessAttempt.objects.filter(username=username).delete()


def release(account, *, actor, action: str) -> bool:
    """« Débloquer » (D-713), au journal sous ``action`` ; faux si rien n'était bloqué."""
    if of_account(account.username) is None:
        return False
    forget(account.username)
    record(action, actor=actor, object_type="account", object_id=account.pk)
    return True
