"""Lecture des jours de travail (lot F6, spec 015, D-268, research.md R6).

``half_days(worker_ids, start, end)`` lit en une requête les réglages de ces personnes jusqu'à
``end``, puis répond jour par jour : la ligne de plus grand ``valid_from`` jusqu'au jour ; sans
ligne, toutes les demi-journées. Inscrite au démarrage dans ``apps.interventions.schedules``
(planning du jour), lue directement par l'app des heures et par ``presence``.
"""

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable
from datetime import date

from apps.interventions.schedules import ALL, HalfDays

from .models import WorkSchedule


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


def half_days(worker_ids: Iterable[int], start: date, end: date) -> Schedules:
    """Réglages des personnes jusqu'à ``end`` (une requête) ; ``start`` n'en retire aucun,
    puisque la ligne en vigueur au premier jour peut dater d'avant."""
    ids = list(worker_ids)
    if not ids:
        return Schedules(())
    return Schedules(WorkSchedule.objects.filter(employee_id__in=ids, valid_from__lte=end))
