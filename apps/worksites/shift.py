"""« Décaler la suite » (recette R32-1, D-801) : le client reporte les travaux. Une étape pas encore
terminée prend un nouveau début ; elle et les suivantes avancent ou reculent d'autant, en un seul
enregistrement : chacune garde son nombre de jours de travail, son moment et son équipe, et chaque
personne reçoit une seule alerte (``notify.record``, D-499).

Le décalage se compte en jours ouvrés (D-271) : un week-end, un jour férié ou une fermeture sur le
chemin se saute et se dit, il n'empêche rien et ne raccourcit aucune étape. ``plan`` calcule
l'aperçu sans rien écrire ; ``apply`` enregistre ce plan. La page renvoie ``Plan.token`` : si une
étape a changé depuis l'aperçu, il n'est plus le même et rien n'est enregistré.
"""

from bisect import bisect_left
from copy import copy
from dataclasses import dataclass
from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.utils.text import capfirst

from apps.core.templatetags.texts import long_date
from apps.interventions import closures, planning

from . import crew, notify, services, states
from .models import Step

# Un nouveau début se choisit dans l'année ; la marge laisse finir la dernière étape, fermetures
# comprises.
MAX_SHIFT = 366
MARGIN = 120
NO_OPEN_DAY = (
    "Aucun jour ouvré à ces dates : vérifiez les horaires et les fermetures de l'entreprise."
)


@dataclass(frozen=True)
class Move:
    """Une étape et ses nouvelles dates."""

    step: Step
    rank: int
    start: date
    end: date

    @property
    def before(self) -> str:
        return states.step_span(self.step.start_date, self.step.end_date)

    @property
    def after(self) -> str:
        return states.step_span(self.start, self.end)

    def moved(self) -> Step:
        """L'étape comme elle serait, sans rien enregistrer : ce que l'aperçu en dit (absences,
        accès trop court) est ce qui se dira après l'enregistrement."""
        step = copy(self.step)
        step.start_date, step.end_date = self.start, self.end
        return step


@dataclass(frozen=True)
class Plan:
    """L'aperçu : les étapes qui changent de dates, dans l'ordre du chantier."""

    moves: tuple[Move, ...]
    later: bool  # plus tard, ou plus tôt
    notes: tuple[str, ...]  # jours fermés sur le chemin
    token: str


def waiting(worksite) -> list[tuple[int, Step]]:
    """Étapes à décaler, avec leur rang : celles qui ne sont pas terminées, dans l'ordre."""
    active = states.ordered(worksite.steps.prefetch_related("team"))
    return [(rank, step) for rank, step in enumerate(active, 1) if step.done_at is None]


def proposed(steps: list[tuple[int, Step]], today: date) -> Step:
    """L'étape proposée : la première qui n'a pas encore commencé, sinon la première."""
    return next((step for _, step in steps if step.start_date >= today), steps[0][1])


def _expected(step: Step, weekdays: frozenset[int]) -> list[date]:
    """Jours de travail d'une étape dont tous les jours sont fermés (D-684) : ses jours de semaine
    comme si l'entreprise était ouverte, au moins un. Deux étapes posées sur une fermeture se
    suivent ainsi encore une fois déplacées."""
    count = (step.end_date - step.start_date).days + 1
    days = [step.start_date + timedelta(days=n) for n in range(count)]
    return [day for day in days if day.weekday() in weekdays] or days[:1]


def _first_from(days: list[date], day: date) -> int:
    """Rang du premier de ces jours à partir de cette date."""
    found = bisect_left(days, day)
    if found == len(days):
        raise ValidationError(NO_OPEN_DAY)
    return found


def _notes(moves, chosen: date, closed, weekdays) -> tuple[str, ...]:
    """Un jour fermé sur le chemin se dit : la date choisie, puis chaque fermeture traversée."""
    notes = []
    first = moves[0]
    if first.start != chosen:
        day = capfirst(long_date(chosen, year=False))
        begins = long_date(first.start, year=False)
        notes.append(f"{day} est fermé : l'étape commence {begins}.")
    last = max(move.end for move in moves)
    names: dict[str, list[date]] = {}
    for day, name in sorted(closed.items()):
        if first.start <= day <= last and day.weekday() in weekdays:
            names.setdefault(name, []).append(day)
    if names:
        shut = " ; ".join(f"{name}, {crew.days_text(days)}" for name, days in names.items())
        notes.append(f"Jours fermés sautés : {shut}.")
    return tuple(notes)


def _token(first: Step, chosen: date, moves) -> str:
    """Ce que l'aperçu montre : l'étape et la date choisies, puis chaque étape avant et après."""
    dates = (
        (move.step.pk, move.step.start_date, move.step.end_date, move.start, move.end)
        for move in moves
    )
    return " ".join([f"{first.pk}@{chosen}", *(":".join(map(str, parts)) for parts in dates)])


def same_choice(token: str, other: str) -> bool:
    """Les deux aperçus répondent à la même étape et à la même date."""
    return token.partition(" ")[0] == other.partition(" ")[0]


def plan(steps: list[tuple[int, Step]], first: Step, chosen: date) -> Plan:
    """Nouvelles dates de ``first``, qui commence le jour choisi (ou le premier jour ouvré
    d'après), et des étapes suivantes. Rien n'est écrit."""
    moving = steps[[step.pk for _, step in steps].index(first.pk) :]
    low = min([chosen, *(step.start_date for _, step in moving)])
    high = max([chosen, *(step.end_date for _, step in moving)])
    high += timedelta(days=MAX_SHIFT + MARGIN)
    closed = closures.closed_days(low, high).days
    opening = planning.opening(low, high, closed)
    weekdays = planning.open_weekdays()
    worked, axis = {}, set(opening.days)
    for _, step in moving:
        days = opening.site_days(step.start_date, step.end_date, step.moment)
        worked[step.pk] = days
        if not days:
            axis.update(_expected(step, weekdays))
    ordered = sorted(axis)
    ready = opening.site_days(low, high, first.moment)
    begins = ready[_first_from(ready, chosen)]
    shift = _first_from(ordered, begins) - _first_from(ordered, first.start_date)
    moves = []
    for rank, step in moving:
        days = worked[step.pk]
        length = len(days or _expected(step, weekdays))
        target = begins
        if step.pk != first.pk:
            place = _first_from(ordered, step.start_date) + shift
            if place >= len(ordered):
                raise ValidationError(NO_OPEN_DAY)
            target = ordered[place]
        ready = opening.site_days(low, high, step.moment)
        start = _first_from(ready, target)
        if start + length > len(ready):
            raise ValidationError(NO_OPEN_DAY)
        after = ready[start : start + length]
        # Mêmes jours de travail : une fin écrite un samedi, par exemple, reste comme elle est.
        if after != days or (step.pk == first.pk and begins != step.start_date):
            moves.append(Move(step=step, rank=rank, start=after[0], end=after[-1]))
    return Plan(
        moves=tuple(moves),
        later=shift > 0,
        notes=_notes(moves, chosen, closed, weekdays) if moves else (),
        token=_token(first, chosen, moves),
    )


def apply(found: Plan, *, actor) -> list[Step]:
    """Enregistre l'aperçu : une correction par étape au journal, une seule alerte par personne.
    La dernière d'abord vers plus tard, la première d'abord vers plus tôt : à chaque instant les
    étapes gardent leur rang, celui que l'alerte écrit."""
    moves = reversed(found.moves) if found.later else found.moves
    with notify.record(actor):
        for move in moves:
            services.update_step(move.step, actor=actor, start_date=move.start, end_date=move.end)
    return [move.step for move in found.moves]
