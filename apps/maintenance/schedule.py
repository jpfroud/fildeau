"""Calendrier des entretiens (research.md R1, R2 ; TM-052) : fonctions pures, sans base ni heure.

Chaque échéance se calcule depuis la première de la série, jamais depuis la précédente, ce qui
garde « le 31 » (31.01 → 28.02 → 31.03) et « le 29 février » (28.02, puis 29.02 les années
bissextiles) :

    rang k      0          1          2          3
    échéance    first_due  due(1)     due(2)     due(3)      due(k) = first_due + k × rythme
    création    due(0)−d   max(due(1)−d, due(0))  …           d = délai d'avance

Le passage part du premier rang dont l'échéance est au moins ``counts_from`` (jour
d'enregistrement, de reprise ou de changement du rythme : jamais de rattrapage avant lui) et
avance tant que le jour de création est arrivé ; une date déjà servie est sautée, même venue
d'une série d'avant un changement de rythme (revue technique, R14) :

    counts_from                     aujourd'hui
        │   ● servie   ● à créer        │   ○ pas encore (création après aujourd'hui)
    ────┼───●──────────●────────────────┼───○──────────▶

Garde-fous : un rang au plus ``MAX_RANK``, et jamais une date au-delà du 31.12.9999 ; passé
l'un ou l'autre, la série est terminée (aucune boucle sans fin, jamais ``OverflowError``).
"""

import calendar
from collections.abc import Container, Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from .models import DEFAULT_LEAD_DAYS, Unit

# Rythme d'un jour sur plus de 130 ans : au-delà, l'entretien est terminé.
MAX_RANK = 50_000
UPCOMING = 3


@dataclass(frozen=True)
class Rhythm:
    """Ce qui fixe les échéances d'un entretien : rythme, départ de la série, délai, fin."""

    every: int
    unit: str
    first_due: date
    lead_days: int = DEFAULT_LEAD_DAYS
    ends_on: date | None = None

    @classmethod
    def of(cls, rule) -> Rhythm:
        return cls(rule.every, rule.unit, rule.first_due, rule.lead_days, rule.ends_on)


@dataclass(frozen=True)
class Next:
    """Une échéance à venir et le jour où sa demande sera créée."""

    due: date
    created: date


def add_months(day: date, months: int) -> date | None:
    """Même jour du mois, ou dernier jour du mois visé ; ``None`` au-delà de l'an 9999."""
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    if year > date.max.year:
        return None
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _add_days(day: date, days: int) -> date | None:
    if days > (date.max - day).days:
        return None
    return day + timedelta(days=days)


def _months(rhythm: Rhythm) -> int:
    return rhythm.every * (12 if rhythm.unit == Unit.YEAR else 1)


def _days(rhythm: Rhythm) -> int:
    return rhythm.every * (7 if rhythm.unit == Unit.WEEK else 1)


def due(rhythm: Rhythm, k: int) -> date | None:
    """Échéance n° ``k`` (0 pour la première) ; ``None`` après la dernière possible."""
    if k < 0 or k > MAX_RANK:
        return None
    if rhythm.unit in (Unit.DAY, Unit.WEEK):
        return _add_days(rhythm.first_due, k * _days(rhythm))
    return add_months(rhythm.first_due, k * _months(rhythm))


@dataclass(frozen=True)
class Restart:
    """Prochaine échéance d'un rythme changé, et la dernière échéance servie d'où elle vient."""

    due: date
    last: date
    steps: int  # rythmes entre les deux : un seul, sauf si les suivantes sont déjà passées
    every: int
    unit: str

    @property
    def note(self) -> str:
        """« 3 mois après celle du 10.01.2027 » (aperçu et message d'enregistrement)."""
        if self.steps == 1:
            return f"{duration(self.every, self.unit)} après celle du {self.last:%d.%m.%Y}"
        rhythm = describe(self.every, self.unit).lower()
        return f"comptée {rhythm} depuis celle du {self.last:%d.%m.%Y}"


def _month_end(day: date) -> int:
    return calendar.monthrange(day.year, day.month)[1]


def restart(rhythm: Rhythm, every: int, unit: str, last: date, today: date) -> Restart | None:
    """Rythme changé : l'échéance suivante se compte depuis la dernière servie, ``last``, jamais
    avant aujourd'hui (constat R08-2, D-776) :

        tous les 12 mois    ● 10.01.2027 (servie) ──────────────────▶ ○ 10.01.2028
        tous les 3 mois     ● 10.01.2027 (servie) ──▶ ○ 10.04.2027, puis 10.07, 10.10…

    « Le 31 » reste le 31 : une échéance ramenée au 28.02 est suivie du 31.05. ``None`` : plus
    d'échéance possible."""
    changed = Rhythm(every, unit, last)
    rank = first_rank(changed, today)
    if rank is None:
        return None
    by_month = unit in (Unit.MONTH, Unit.YEAR)
    kept = rhythm.first_due.day if by_month and last.day == _month_end(last) else 0
    # Le jour gardé (le 31) peut rendre encore à venir l'échéance d'un rang plus tôt.
    for k in range(max(1, rank - 1), max(1, rank) + 1):
        found = due(changed, k)
        if found is None:
            return None
        if kept > found.day:
            found = found.replace(day=min(kept, _month_end(found)))
        if found >= today:
            return Restart(found, last, k, every, unit)
    return None


def _created(rhythm: Rhythm, current: date, previous: date | None) -> date:
    """Jour de création : le délai avant l'échéance, jamais avant l'échéance précédente."""
    lead = min(rhythm.lead_days, (current - date.min).days)
    day = current - timedelta(days=lead)
    return max(day, previous) if previous is not None else day


def creation_day(rhythm: Rhythm, k: int) -> date | None:
    """Jour où la demande de l'échéance n° ``k`` est créée (D-251)."""
    current = due(rhythm, k)
    if current is None:
        return None
    return _created(rhythm, current, due(rhythm, k - 1) if k > 0 else None)


def first_rank(rhythm: Rhythm, since: date) -> int | None:
    """Premier rang dont l'échéance est au moins ``since`` ; ``None`` si la série est finie."""
    if since <= rhythm.first_due:
        return 0
    if rhythm.unit in (Unit.DAY, Unit.WEEK):
        k = -(-(since - rhythm.first_due).days // _days(rhythm))
    else:
        # Estimation au mois près : l'échéance de ce rang tombe au plus tard le mois de
        # ``since`` ; si elle est avant ``since``, la suivante est le mois d'après.
        elapsed = (since.year - rhythm.first_due.year) * 12 + since.month - rhythm.first_due.month
        k = elapsed // _months(rhythm)
        current = due(rhythm, k)
        if current is not None and current < since:
            k += 1
    return k if due(rhythm, k) is not None else None


def _series(rhythm: Rhythm, since: date) -> Iterator[Next]:
    """Échéances depuis ``since`` jusqu'à la fin de la série, avec leur jour de création."""
    k = first_rank(rhythm, since)
    if k is None:
        return
    previous = due(rhythm, k - 1) if k > 0 else None
    while (current := due(rhythm, k)) is not None:
        if rhythm.ends_on is not None and current > rhythm.ends_on:
            return
        yield Next(current, _created(rhythm, current, previous))
        previous = current
        k += 1


def pending(rhythm: Rhythm, since: date, served: Container[date], today: date) -> list[date]:
    """Échéances sans demande dont le jour de création est arrivé, dans l'ordre (R2)."""
    found = []
    for step in _series(rhythm, since):
        if step.created > today:
            break
        if step.due not in served:
            found.append(step.due)
    return found


def upcoming(
    rhythm: Rhythm, since: date, served: Container[date], count: int = UPCOMING
) -> list[Next]:
    """Prochaines échéances sans demande (fiche, liste, aperçu du formulaire)."""
    found = []
    for step in _series(rhythm, since):
        if step.due not in served:
            found.append(step)
            if len(found) == count:
                break
    return found


def next_due(rhythm: Rhythm, since: date, served: Container[date]) -> date | None:
    """Prochaine échéance sans demande ; ``None`` : l'entretien est terminé."""
    found = upcoming(rhythm, since, served, count=1)
    return found[0].due if found else None


_WORDS = {
    Unit.DAY: ("Tous les jours", "Tous les {n} jours"),
    Unit.WEEK: ("Toutes les semaines", "Toutes les {n} semaines"),
    Unit.MONTH: ("Tous les mois", "Tous les {n} mois"),
    Unit.YEAR: ("Tous les ans", "Tous les {n} ans"),
}


_DURATIONS = {
    Unit.DAY: ("jour", "jours"),
    Unit.WEEK: ("semaine", "semaines"),
    Unit.MONTH: ("mois", "mois"),
    Unit.YEAR: ("an", "ans"),
}


def duration(every: int, unit: str) -> str:
    """La durée d'un rythme : « 3 mois », « 1 an », « 2 semaines »."""
    return f"{every} {_DURATIONS[Unit(unit)][every > 1]}"


def describe(every: int, unit: str) -> str:
    """Le rythme en toutes lettres : « Tous les 6 mois », « Toutes les 2 semaines »."""
    one, many = _WORDS[Unit(unit)]
    return one if every == 1 else many.format(n=every)
