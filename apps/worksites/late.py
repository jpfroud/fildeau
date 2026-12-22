"""Étapes en retard à signaler à la Direction (D-223, FR-031, FR-032 ; research.md R4).

Une étape est en retard quand elle est active, non terminée et que sa date de fin est passée
(``end_date < today``) : la même règle que ``states.step_state`` (un test de parité le
garde). Elle est à signaler tant que cette date de fin ne l'a pas encore été
(``late_notice_end`` vide ou différente) ; jamais pour un chantier annulé ou facturé.

``claim_newly_late`` prend ces étapes sous verrou sans attendre (``skip_locked``) et note la
date de fin signalée : deux passes en même temps ne signalent jamais deux fois la même étape.
L'appelant tient la transaction : si son écriture échoue, rien n'est marqué et la passe
suivante recommence.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from django.db.models import F

from . import states
from .models import Step, Worksite


def pending(today: date):
    """Étapes en retard dont la date de fin n'a pas encore été signalée (une requête)."""
    return Step.objects.filter(
        removed_at__isnull=True,
        done_at__isnull=True,
        end_date__lt=today,
        worksite__cancelled_at__isnull=True,
        worksite__invoice_reference="",
    ).exclude(late_notice_end=F("end_date"))


@dataclass(frozen=True)
class LateStep:
    position: int  # rang de l'étape dans son chantier (« étape 2 »)
    end: date


@dataclass(frozen=True)
class LateWorksite:
    """Un chantier et ses étapes nouvellement signalées, dans l'ordre du chantier."""

    worksite: Worksite
    steps: tuple[LateStep, ...]


def claim_newly_late(today: date) -> list[LateWorksite]:
    """Prend les étapes à signaler, note leur date de fin signalée et les rend groupées par
    chantier (ordre des numéros). À appeler dans une transaction."""
    claimed = list(
        pending(today)
        .select_for_update(skip_locked=True, of=("self",))
        .order_by("worksite_id", "start_date", "end_date", "pk")
        .values_list("pk", "worksite_id")
    )
    if not claimed:
        return []
    ids = [pk for pk, _ in claimed]
    Step.objects.filter(pk__in=ids).update(late_notice_end=F("end_date"))
    worksite_ids = {worksite_id for _, worksite_id in claimed}
    siblings: dict[int, list[Step]] = {}
    for step in (
        Step.objects.active()
        .filter(worksite_id__in=worksite_ids)
        .only("pk", "worksite_id", "start_date", "end_date", "removed_at")
    ):
        siblings.setdefault(step.worksite_id, []).append(step)
    worksites = Worksite.objects.in_bulk(worksite_ids)
    found = []
    for worksite_id in sorted(worksite_ids, key=lambda pk: worksites[pk].number):
        steps = siblings[worksite_id]
        ranks = states.positions(steps)
        ends = {step.pk: step.end_date for step in steps}
        mine = sorted(pk for pk, owner in claimed if owner == worksite_id)
        found.append(
            LateWorksite(
                worksite=worksites[worksite_id],
                steps=tuple(
                    sorted(
                        (LateStep(ranks[pk][0], ends[pk]) for pk in mine),
                        key=lambda step: step.position,
                    )
                ),
            )
        )
    return found


# Fin annoncée après la fin prévue (cahier de recette, V7 ; D-534) ---------------------------


@dataclass(frozen=True)
class Announced:
    """Fin annoncée par un sous-traitant après la fin prévue de son étape : le chantier, le rang
    de l'étape et les deux dates, rien d'autre (jamais un nom, une adresse ou un prix)."""

    worksite: Worksite
    position: int
    planned: date
    announced: date


_announced_listeners: list[Callable] = []


def register_announced(listener: Callable) -> Callable:
    """Inscrit un auditeur ``(found, actor)`` ; les notifications (dernière couche) s'y
    inscrivent au démarrage : cette app ne les importe pas (tests/test_boundaries.py)."""
    if listener not in _announced_listeners:
        _announced_listeners.append(listener)
    return listener


def announced(step: Step, *, actor, previous: date | None = None) -> None:
    """Appelée par ``services.announce_end``, dans sa transaction : si la fin annoncée dépasse
    la fin prévue, chaque auditeur reçoit ``Announced``. Une fin à la date prévue ou avant ne
    prévient personne ; ``previous`` (la fin annoncée d'avant) non plus quand seule la remarque
    change (revue GStack du lot, D-539) : la Direction a déjà ces deux dates."""
    end = step.announced_end
    if end is None or end <= step.end_date or end == previous:
        return
    siblings = (
        Step.objects.active()
        .filter(worksite_id=step.worksite_id)
        .only("pk", "worksite_id", "start_date", "end_date", "removed_at")
    )
    position = states.positions(siblings)[step.pk][0]
    found = Announced(step.worksite, position, step.end_date, end)
    for listener in _announced_listeners:
        listener(found, actor)
