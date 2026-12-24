"""Lecture des jours de travail (lot F6, spec 015, D-268, research.md R6).

``half_days(worker_ids, start, end)`` lit en une requête les réglages de ces personnes jusqu'à
``end``, puis répond jour par jour : la ligne de plus grand ``valid_from`` jusqu'au jour ; sans
ligne, toutes les demi-journées. Inscrite au démarrage dans ``apps.interventions.schedules``
(planning du jour), lue directement par l'app des heures et par ``presence``.

``save_schedule`` enregistre le réglage d'une date (Direction, FR-030) : une même date se met à
jour, une autre date crée une ligne ; l'historique reste ; journal ``work_schedule.set``. Une date
passée ne change pas une semaine validée, lue dans son relevé (D-266).
"""

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import date
from functools import partial

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.core.audit import record
from apps.core.working_hours import SHORT_DAYS, company_hours
from apps.interventions.schedules import ALL, HalfDays

from .models import HALF_DAY_FIELDS as FIELDS
from .models import WEEKDAYS, WorkSchedule

# Les quatorze demi-journées (FIELDS) sont dans l'ordre du formulaire : lundi matin … dimanche.
EVERY_HALF_DAY = dict.fromkeys(FIELDS, True)


class Schedules:
    """Réglages lus pour une période ; ``of(worker_id, day)`` rend ses demi-journées."""

    def __init__(self, rows: Iterable[WorkSchedule]):
        self._dates: dict[int, list[date]] = defaultdict(list)
        self._rows: dict[int, list[WorkSchedule]] = defaultdict(list)
        for row in sorted(rows, key=lambda item: (item.employee_id, item.valid_from)):
            self._dates[row.employee_id].append(row.valid_from)
            self._rows[row.employee_id].append(row)

    def row(self, worker_id: int, day: date) -> WorkSchedule | None:
        """Le réglage en vigueur ce jour-là, ou None (toutes les demi-journées)."""
        index = bisect_right(self._dates.get(worker_id, []), day)
        return self._rows[worker_id][index - 1] if index else None

    def of(self, worker_id: int, day: date) -> HalfDays:
        found = self.row(worker_id, day)
        if found is None:
            return ALL
        morning, afternoon = found.half_days(day.weekday())
        return HalfDays(morning, afternoon)

    def works(self, worker_id: int) -> Callable[[date], HalfDays]:
        """Ses demi-journées, jour par jour (calcul des vacances, D-542)."""
        return partial(self.of, worker_id)


def half_days(worker_ids: Iterable[int], start: date, end: date) -> Schedules:
    """Réglages des personnes jusqu'à ``end`` (une requête) ; ``start`` n'en retire aucun,
    puisque la ligne en vigueur au premier jour peut dater d'avant."""
    ids = list(worker_ids)
    if not ids:
        return Schedules(())
    return Schedules(WorkSchedule.objects.filter(employee_id__in=ids, valid_from__lte=end))


def values_of(row: WorkSchedule | None) -> dict[str, bool]:
    """Les quatorze demi-journées d'une ligne ; sans ligne, toutes."""
    if row is None:
        return dict(EVERY_HALF_DAY)
    return {name: getattr(row, name) for name in FIELDS}


def opened_fields() -> frozenset[str]:
    """Les demi-journées où l'entreprise ouvre, d'après ses horaires ; toutes s'ils manquent."""
    opened = set(FIELDS)
    for day in company_hours():
        name = WEEKDAYS[day.weekday]
        if not (day.morning_start and day.morning_end):
            opened.discard(f"{name}_morning")
        if not (day.afternoon_start and day.afternoon_end):
            opened.discard(f"{name}_afternoon")
    return frozenset(opened)


def shown_summary(values: dict[str, bool], opened: frozenset[str]) -> str:
    """Un réglage à l'écran : jamais un jour fermé (constat R45-1, D-843)."""
    if opened and opened != set(FIELDS) and all(values[name] for name in opened):
        return "chaque demi-journée où l'entreprise travaille"
    return summary({name: value and name in opened for name, value in values.items()})


def summary(values: dict[str, bool], valid_from: date | None = None) -> str:
    """« lun., mar., mer., jeu., ven. matin, à partir du 04.01.2027 » (journal, historique)."""
    parts = []
    for index, name in enumerate(WEEKDAYS):
        morning, afternoon = values[f"{name}_morning"], values[f"{name}_afternoon"]
        if morning and afternoon:
            parts.append(SHORT_DAYS[index])
        elif morning:
            parts.append(f"{SHORT_DAYS[index]} matin")
        elif afternoon:
            parts.append(f"{SHORT_DAYS[index]} après-midi")
    if len(parts) == len(WEEKDAYS) and all(values.values()):
        text = "toutes les demi-journées"
    else:
        text = ", ".join(parts) if parts else "aucune demi-journée"
    return f"{text}, à partir du {valid_from:%d.%m.%Y}" if valid_from else text


def in_force(person, day: date) -> WorkSchedule | None:
    """La ligne en vigueur ce jour-là, ou None (toutes les demi-journées)."""
    return half_days([person.pk], day, day).row(person.pk, day)


def history(person) -> list[WorkSchedule]:
    """Toutes ses lignes, la plus récente d'abord (rien ne s'efface)."""
    return list(
        WorkSchedule.objects.filter(employee=person)
        .select_related("created_by", "updated_by")
        .order_by("-valid_from")
    )


@transaction.atomic
def save_schedule(person, *, valid_from: date, values: dict[str, bool], actor) -> bool:
    """Réglage de cette date (Direction) : la ligne est créée ou mise à jour, au journal ;
    faux si rien ne change."""
    if not actor.allows("direction"):
        raise PermissionDenied
    values = {name: bool(values.get(name)) for name in FIELDS}
    # Le verrou du compte sérialise deux enregistrements de la même personne.
    get_user_model().objects.select_for_update().filter(pk=person.pk).first()
    row = WorkSchedule.objects.filter(employee=person, valid_from=valid_from).first()
    if row is None:
        before = in_force(person, valid_from)
        if values_of(before) == values:
            return False
        old = summary(values_of(before), before.valid_from if before else None)
        row = WorkSchedule.objects.create(
            employee=person, valid_from=valid_from, created_by=actor, **values
        )
    else:
        if values_of(row) == values:
            return False
        old = summary(values_of(row), valid_from)
        for name, value in values.items():
            setattr(row, name, value)
        row.updated_by = actor
        row.updated_at = timezone.now()
        row.save(update_fields=[*FIELDS, "updated_by", "updated_at"])
    record(
        "work_schedule.set",
        actor=actor,
        object_type="work_schedule",
        object_id=row.pk,
        field="half_days",
        old_value=old,
        new_value=summary(values, valid_from),
    )
    return True
