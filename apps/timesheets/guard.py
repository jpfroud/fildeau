"""Garde des semaines validées (lot F6, spec 015, D-266, research.md R3).

Appelée par chaque écriture d'heures dans sa transaction (``apps.interventions.timekeeping``) :
saisies et retraits du terrain, ajouts, corrections et retraits du bureau, heures
supplémentaires notées et retirées. Jamais pour une absence, un jour férié, les horaires ni les
jours de travail (FR-016).

1. Elle verrouille d'un coup les comptes concernés, par clé croissante, sans jointure : le
   verrou que les saisies prennent déjà (``fieldwork._locked_workers``). La validation prend
   les mêmes ; une saisie et une validation simultanées passent l'une après l'autre.
2. Puis elle refuse un jour d'une semaine validée, en nommant la personne et la semaine.

Aucune ``IntegrityError`` n'est attrapée : sous ``ATOMIC_REQUESTS``, une erreur attrapée sans
point de sauvegarde casserait la transaction de la requête (revue technique, constat 1.3).
"""

from collections.abc import Iterable
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from apps.core.templatetags.texts import de
from apps.interventions.planning import monday_of

from .models import WeekValidation

ASK_THE_DIRECTION = "La Direction doit d'abord la rouvrir."
ASK_A_CORRECTION = "Demandez une correction depuis « Mes heures »."


def week_span(monday: date) -> str:
    """« du 14 au 20.12.2026 », « du 28.12.2026 au 03.01.2027 »."""
    sunday = monday + timedelta(days=6)
    if monday.year != sunday.year:
        return f"du {monday:%d.%m.%Y} au {sunday:%d.%m.%Y}"
    if monday.month != sunday.month:
        return f"du {monday:%d.%m} au {sunday:%d.%m.%Y}"
    return f"du {monday:%d} au {sunday:%d.%m.%Y}"


def locked_message(worker, monday: date, *, actor=None) -> str:
    """Message du refus ; pour soi, il dit comment demander une correction."""
    own = actor is not None and actor.pk == worker.pk
    return (
        f"La semaine {week_span(monday)} {de(worker.display_name)} est validée : rien n'est "
        f"enregistré. {ASK_A_CORRECTION if own else ASK_THE_DIRECTION}"
    )


def lock_accounts(worker_ids: Iterable[int]) -> list:
    """Comptes verrouillés d'un coup, par clé croissante (``of=("self",)``, sans jointure)."""
    ids = sorted(set(worker_ids))
    if not ids:
        return []
    return list(
        get_user_model().objects.select_for_update(of=("self",)).filter(pk__in=ids).order_by("pk")
    )


def check_open(worker_ids: Iterable[int], days: Iterable[date], *, actor=None) -> None:
    """Refuse (``ValidationError``) si un de ces jours est dans une semaine validée d'une de
    ces personnes ; les comptes restent verrouillés jusqu'à la fin de la transaction."""
    accounts = {account.pk: account for account in lock_accounts(worker_ids)}
    mondays = sorted({monday_of(day) for day in days})
    if not accounts or not mondays:
        return
    found = (
        WeekValidation.objects.filter(
            worker_id__in=accounts, monday__in=mondays, reopened_at__isnull=True
        )
        .order_by("monday", "worker_id")
        .values_list("worker_id", "monday")
        .first()
    )
    if found is not None:
        worker_id, monday = found
        raise ValidationError(locked_message(accounts[worker_id], monday, actor=actor))
