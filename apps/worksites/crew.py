"""L'équipe d'une étape et ses jours (recette, D-684) : ce qui empêche une étape de se faire comme
prévu, dit au bureau là où il peut le corriger, sans jamais bloquer ni créer d'alerte.

- Tous ses jours sont fermés (R28-2) : elle reste au planning, « Fermé » (D-629), et la fiche dit
  qu'elle est à déplacer. Tous ceux qui voient la fiche le lisent.
- Une personne de son équipe est absente pendant l'étape, ou n'y travaille aucun jour (R46-2). Les
  autres jours d'un temps partiel ne se disent pas : l'équipe avance sans lui ces jours-là (D-626).
- L'accès d'un sous-traitant finit avant elle (R40-4), avec la page qui le prolonge.

``warnings`` : les phrases après un enregistrement ; ``plans`` : ce que chacun a déjà entre deux
dates, sous son nom au choix de l'équipe, sans motif d'absence (D-462). Lectures en nombre fixe,
quels que soient le nombre d'étapes, de personnes et de jours.
"""

from dataclasses import dataclass
from datetime import date

from django.urls import reverse
from django.utils.html import format_html

from apps.core.templatetags.texts import de, long_date, unbroken
from apps.interventions import absences, closures, planning, schedules
from apps.interventions.appointments import (
    IN_A_SENTENCE,
    SHORT,
    Appointment,
    AppointmentSlot,
    overlapping_days,
)
from apps.interventions.availability import NOTHING_PLANNED
from apps.interventions.planned import INTERVENTION, MEETING, STEP, planned_work

# Hors de ces bornes, une date tapée de travers (« 0026 ») : aucune journée à lire sous les noms.
MAX_DAYS = 366
YEARS = range(2000, 2101)
# Plusieurs travaux de la même sorte : leur nombre, pas leur liste.
LISTED = 2
COUNTED = {
    INTERVENTION: "interventions",
    MEETING: "rendez-vous",
    STEP: "étapes de chantier",
}


def _span(step) -> Appointment:
    return Appointment(step.start_date, step.end_date, step.slot, step.start_time, step.end_time)


def days_text(days) -> str:
    """« le lundi 11.01 », « du 11.01 au 15.01 »."""
    first, last = min(days), max(days)
    if first == last:
        return f"le {long_date(first, year=False)}"
    return f"du {first:%d.%m} au {last:%d.%m}"


# Jours fermés (R28-2) ----------------------------------------------------------------------------


@dataclass(frozen=True)
class _Calendar:
    """Jours ouvrés et fermetures d'une période, lus une fois pour toutes ses étapes."""

    opening: planning.Opening
    closed: closures.ClosedDays

    def days(self, step) -> list[date]:
        """Jours que l'étape occupe : la règle du planning (D-271, D-497)."""
        return self.opening.site_days(step.start_date, step.end_date, step.moment)

    def names(self, step) -> str:
        """« Noël, Fermeture annuelle » : ce qui ferme ses jours ; vide pour un week-end."""
        found = (
            name
            for day, name in sorted(self.closed.days.items())
            if step.start_date <= day <= step.end_date
        )
        return ", ".join(dict.fromkeys(found))


def _calendar(steps) -> _Calendar:
    first = min(step.start_date for step in steps)
    last = max(step.end_date for step in steps)
    closed = closures.closed_days(first, last)
    return _Calendar(planning.opening(first, last, closed.days), closed)


def shut(steps) -> dict[int, str]:
    """Phrase de chaque étape pas terminée dont aucun jour n'est ouvré, par étape : « Tous ses
    jours sont fermés (Fermeture annuelle) : à déplacer. »"""
    waiting = [step for step in steps if step.done_at is None and step.removed_at is None]
    if not waiting:
        return {}
    calendar = _calendar(waiting)
    found = {}
    for step in waiting:
        if not calendar.days(step):
            names = calendar.names(step)
            why = f" ({names})" if names else ""
            found[step.pk] = f"Tous ses jours sont fermés{why} : à déplacer."
    return found


# Sous-traitants (R39-2, R40-4) --------------------------------------------------------------------


def ends_early(person, step) -> bool:
    """L'accès de ce sous-traitant finit avant la fin d'une étape pas encore terminée."""
    return (
        person.access_ends_on is not None
        and step.done_at is None
        and person.access_ends_on < step.end_date
    )


def access_url(person) -> str:
    """Où le bureau prolonge son accès : « Fin de l'accès », sur sa fiche à modifier."""
    return reverse("subcontractors:edit", args=[person.pk])


@dataclass(frozen=True)
class Outsider:
    """Un sous-traitant de l'équipe d'une étape, au bureau : de quelle entreprise il vient, et son
    accès s'il finit avant l'étape (« accès jusqu'au 05.01 », « accès terminé »)."""

    name: str
    company: str
    access: str = ""
    url: str = ""


def outsider(person, step, today: date, *, moving: bool = True) -> Outsider:
    """``moving`` : le chantier avance encore, ni annulé ni facturé ; sinon son accès ne se dit
    plus, il n'y a rien à prolonger."""
    access = ""
    if moving and ends_early(person, step):
        still = person.access_open(today)
        access = f"accès jusqu'au {person.access_ends_on:%d.%m}" if still else "accès terminé"
    return Outsider(
        name=person.display_name,
        company=person.company.name,
        access=access,
        url=access_url(person) if access else "",
    )


# Après l'enregistrement ---------------------------------------------------------------------------


def _absence_warnings(step, team: dict, days: list[date], found) -> list[str]:
    span = _span(step)
    texts = []
    for absence in found:
        if absence.worker_id not in team:
            continue
        touched = [day for day in overlapping_days(span, absence.span()) if day in days]
        if not touched:
            continue
        reason = absence.get_reason_display().lower()
        if absence.period != AppointmentSlot.JOURNEE:
            reason = f"{reason}, {SHORT[absence.period]}"
        texts.append(
            f"Attention : absence {de(team[absence.worker_id].display_name)} pendant l'étape "
            f"« {step.label} », {days_text(touched)} ({reason})."
        )
    return texts


def _works(half, slot: str) -> bool:
    if slot == AppointmentSlot.MATIN:
        return half.morning
    if slot == AppointmentSlot.APRES_MIDI:
        return half.afternoon
    return not half.none


def warnings(steps, today: date) -> list[str]:
    """Ce que le bureau doit savoir des étapes qu'il vient d'enregistrer, une phrase par constat :
    jours tous fermés, absences, personne qui n'y travaille aucun jour, accès trop court."""
    steps = [step for step in steps if step.done_at is None and step.removed_at is None]
    if not steps:
        return []
    calendar = _calendar(steps)
    teams = {step.pk: {person.pk: person for person in step.team.all()} for step in steps}
    everyone = {pk for team in teams.values() for pk in team}
    first = min(step.start_date for step in steps)
    last = max(step.end_date for step in steps)
    away = []
    halves = schedules.half_days(everyone, first, last)
    if everyone:
        away = list(
            absences.in_force(first, last)
            .filter(worker__in=everyone)
            .order_by("start_date", "worker__last_name", "worker__first_name", "pk")
        )
    texts = []
    short: dict[int, tuple] = {}  # accès : une phrase par personne, pour sa dernière étape
    for step in steps:
        team, days = teams[step.pk], calendar.days(step)
        if not days:
            names = calendar.names(step)
            why = f" ({names})" if names else ""
            texts.append(
                f"Attention : tous les jours de l'étape « {step.label} » sont fermés{why} : "
                "déplacez-la."
            )
        texts += _absence_warnings(step, team, days, away)
        for person in sorted(team.values(), key=planning.name_order):
            if days and not any(_works(halves.of(person.pk, day), step.slot) for day in days):
                texts.append(
                    f"Attention : {person.display_name} ne travaille aucun jour de l'étape "
                    f"« {step.label} »."
                )
            if ends_early(person, step):
                kept = short.get(person.pk)
                if kept is None or kept[1].end_date < step.end_date:
                    short[person.pk] = (person, step)
    access = [_access_warning(person, step, today) for person, step in short.values()]
    return [unbroken(text) for text in texts] + access


def _access_warning(person, step, today: date) -> str:
    verb = "finit" if person.access_open(today) else "a pris fin"
    return format_html(
        "L'accès {} {} le {}, avant la fin de l'étape «\u00a0{}\u00a0». "
        '<a href="{}">Prolonger l\'accès</a>',
        de(person.display_name),
        verb,
        f"{person.access_ends_on:%d.%m.%Y}",
        step.label,
        access_url(person),
    )


# Au choix de l'équipe (R46-2) ---------------------------------------------------------------------


def _absence_line(absence, start: date, end: date) -> str:
    """« Absent du 11.01 au 15.01 », « Absent le matin, le lundi 11.01 » : jamais le motif."""
    days = (max(start, absence.start_date), min(end, absence.end_date))
    when = days_text(days)
    if absence.period != AppointmentSlot.JOURNEE:
        when = f"{IN_A_SENTENCE[absence.period]}, {when}"
    return f"Absent {when}"


def _off_line(halves, pk: int, days: list[date]) -> str:
    """Jours entiers non travaillés d'un temps partiel, parmi les jours ouvrés de la période."""
    off = [day for day in days if halves.of(pk, day).none]
    if not off:
        return ""
    if len(off) == len(days):
        return "Ne travaille aucun de ces jours"
    if len(off) == 1:
        return f"Ne travaille pas {days_text(off)}"
    return f"Ne travaille pas {len(off)} de ces jours"


def _work_lines(works) -> list[str]:
    """Une ligne par travail ; au-delà de deux de la même sorte, leur nombre et leurs dates."""
    lines = []
    for kind, plural in COUNTED.items():
        mine = [work for work in works if work.kind == kind]
        if len(mine) > LISTED:
            days = [day for work in mine for day in work.days]
            lines.append(f"{len(mine)} {plural} {days_text(days)}")
            continue
        for work in mine:
            name = work.label.removeprefix("l'").removeprefix("le ")
            lines.append(f"{name[:1].upper()}{name[1:]}, {days_text(work.days)}")
    return lines


def readable(start, end) -> bool:
    """Deux dates qui font une période, dans des bornes possibles."""
    return (
        isinstance(start, date)
        and isinstance(end, date)
        and start.year in YEARS
        and end.year in YEARS
        and 0 <= (end - start).days < MAX_DAYS
    )


def plans(people, start: date, end: date, *, besides=None) -> dict[int, list[str]]:
    """Ce que chacun a déjà entre ces deux dates (``readable``), par personne : absences (sans
    motif), jours non travaillés, interventions, rendez-vous, autres étapes ; « Rien de planifié »
    sinon. ``besides`` : l'étape corrigée, qui ne compte pas contre elle-même."""
    lines: dict[int, list[str]] = {person.pk: [] for person in people}
    if not lines:
        return {}
    ids = list(lines)
    away = absences.in_force(start, end).filter(worker__in=ids).order_by("start_date", "pk")
    for absence in away:
        lines[absence.worker_id].append(_absence_line(absence, start, end))
    opened = sorted(planning.open_days(start, end))
    halves = schedules.half_days(ids, start, end)
    planned = planned_work(ids, start, end)
    period = Appointment(start, end, AppointmentSlot.JOURNEE)
    for pk, found in lines.items():
        if off := _off_line(halves, pk, opened):
            found.append(off)
        works = [
            work
            for item in planned.get(pk, ())
            if besides is None or item.key != (STEP, besides.pk)
            if (work := item.during(period))
        ]
        found += _work_lines(works)
        if not found:
            found.append(NOTHING_PLANNED)
    return lines
