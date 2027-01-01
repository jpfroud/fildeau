"""Règles pures de la journée comptée (lot F6, spec 015, D-260, research.md R2).

Aucune base de données : ``days`` lit les faits d'un jour (horaires, demi-journées travaillées,
jour férié, fermeture, absence, saisies, heures notées) et ces fonctions comptent, en minutes
depuis minuit, sur des intervalles demi-ouverts [début, fin).

1. Plages de base : les plages du jour, limitées aux demi-journées travaillées
   (``DayHours.limited``, la méthode que lit aussi le planning du jour). Rien avant l'entrée,
   un jour férié observé, une fermeture, sans horaires saisis, ni pour un compte qui n'est plus
   suivi ; une absence retire sa plage, ou les deux pour une journée.
2. Pause : entre la fin du matin et le début de l'après-midi, seulement si les deux plages sont
   travaillées ; elle ne compte jamais.
3. Saisies avec leurs heures : leur union, pour qu'aucune minute ne compte deux fois. Hors des
   plages et de la pause : « hors des heures », ajouté ; dans les plages : « pendant les
   plages », déjà dans la journée de base (servi au total d'un chantier).
4. Durées sans heures : entières « hors des heures » si le jour n'a pas de plage ou si elles
   portent la marque ; sinon « pendant les plages ».
5. Total : base + hors des heures + heures notées, compté à 16 h au plus ; le surplus est
   indiqué. « Heures supplémentaires » = total compté − journée de base, qui s'arrête aux mêmes
   16 h : des horaires absurdes, enregistrés avant d'être refusés (12 h par jour au plus,
   ``apps/core/working_hours.py``), ne donnent jamais d'heures négatives (D-714).
6. Aujourd'hui, la journée de base s'arrête à l'instant ; les saisies et les heures notées
   comptent entières, puisqu'elles sont enregistrées après coup.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta

from apps.interventions.appointments import AppointmentSlot
from apps.interventions.availability import DayHours, span_label
from apps.interventions.models import OUTSIDE_SUFFIX, duration_label
from apps.interventions.schedules import ALL, HalfDays

MAX_COUNTED = 16 * 60
SNAPSHOT_VERSION = 1

# Types du jour, dans leur ordre (research.md R2, point 7).
BEFORE_START = "before_start"
HOLIDAY = "holiday"
CLOSURE = "closure"
OFF = "off"
ABSENCE = "absence"
WORK = "work"
KINDS = (BEFORE_START, HOLIDAY, CLOSURE, OFF, ABSENCE, WORK)

WORK_LABEL = "Travail"
OFF_LABEL = "Non travaillé"
BEFORE_START_LABEL = "Avant l'entrée"
AFTER_LEAVING_LABEL = "Après le départ"  # D-868, D-893
# Recette P50-1 (D-788) : avant « Heures suivies depuis le » (« Horaires »), rien n'est attendu.
BEFORE_TRACKING_LABEL = "Avant le suivi des heures"
HALF_ABSENCE = {
    AppointmentSlot.MATIN: "absence le matin",
    AppointmentSlot.APRES_MIDI: "absence l'après-midi",
}
# Libellé court d'une case de la grille du téléphone (research.md R10).
SHORT = {HOLIDAY: "Férié", CLOSURE: "Fermé", OFF: "—", BEFORE_START: "—"}
SHORT_ABSENCE = {"Congé": "Congé", "Formation": "Form."}
NOTHING = "—"


def hours_text(minutes: int) -> str:
    """« 8 h », « 2 h 30 », « 45 min », ou « 0 h »."""
    return duration_label(minutes) if minutes else "0 h"


@dataclass(frozen=True)
class Entry:
    """Une saisie d'heures du jour : début et fin en minutes, ou une durée seule (marquée ou
    non), et le numéro de son intervention."""

    minutes: int
    start: int | None = None
    end: int | None = None
    outside: bool = False
    number: str = ""

    @property
    def text(self) -> str:
        if self.start is not None:
            return span_label(self.start, self.end)
        return duration_label(self.minutes) + (OUTSIDE_SUFFIX if self.outside else "")


@dataclass(frozen=True)
class Item:
    """Ce que la journée montre de ses interventions et de ses heures notées, en texte."""

    number: str
    text: str


@dataclass(frozen=True)
class DayFacts:
    """Ce que ``days`` a lu d'un jour pour une personne."""

    day: date
    hours: DayHours | None = None  # horaires du jour de la semaine ; None : pas saisis
    half_days: HalfDays = ALL
    holiday: str = ""  # nom du jour férié observé
    closure: str = ""  # nom de la fermeture
    absence: str = ""  # moment de l'absence en vigueur (journée, matin, après-midi), ou vide
    absence_label: str = ""  # « Congé », « Formation » ou « Absence »
    before_start: bool = False
    before_tracking: bool = False  # avant « Heures suivies depuis le » (recette P50-1)
    after_leaving: bool = False  # après son dernier jour
    tracked: bool = True  # faux : compte désactivé ou qui n'intervient plus
    entries: tuple[Entry, ...] = ()
    overtime: int = 0
    overtime_items: tuple[Item, ...] = ()
    now: int | None = None  # aujourd'hui : l'instant, en minutes
    future: bool = False


@dataclass(frozen=True)
class DayCount:
    """Journée comptée d'une personne : calculée, ou tirée du relevé d'une semaine validée."""

    day: date
    kind: str
    label: str
    base: int = 0
    inside: int = 0
    outside: int = 0
    overtime: int = 0
    total: int = 0
    surplus: int = 0
    items: tuple[Item, ...] = ()
    # Semaine validée : sa validation, et le calcul du moment pour l'écart (``days``).
    validation: object = field(default=None, compare=False, repr=False)
    live: DayCount | None = field(default=None, compare=False, repr=False)
    # Plages de base du jour (arrêtées à l'instant pour aujourd'hui), puis les mêmes moins les
    # heures d'intervention saisies, en minutes : la répartition entre chantiers (spec 024, R8) et
    # ce que les interventions leur retirent (R17-1, D-683).
    ranges: tuple[tuple[int, int], ...] = field(default=(), compare=False, repr=False)
    free: tuple[tuple[int, int], ...] = field(default=(), compare=False, repr=False)

    @property
    def extra(self) -> int:
        """Heures en plus de la journée de base (FR-006)."""
        return self.total - self.base

    @property
    def validated(self) -> bool:
        return self.validation is not None

    @property
    def differs(self) -> bool:
        """Écart entre le relevé et le calcul du moment (type ou minutes)."""
        return self.live is not None and _figures(self.live) != _figures(self)

    @property
    def short(self) -> str:
        """Libellé court de la grille du téléphone : « 8 h », « Férié », « Congé », « Abs. »."""
        if self.total:
            return hours_text(self.total)
        if self.kind == ABSENCE:
            return SHORT_ABSENCE.get(self.label, "Abs.")
        return SHORT.get(self.kind, NOTHING)

    @property
    def total_text(self) -> str:
        return hours_text(self.total)


def _figures(day: DayCount) -> tuple:
    return (
        day.kind,
        day.base,
        day.inside,
        day.outside,
        day.overtime,
        day.total,
        day.surplus,
    )


# Intervalles ---------------------------------------------------------------------------------


def _merged(ranges: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(ranges):
        if start >= end:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _length(ranges: Iterable[tuple[int, int]]) -> int:
    return sum(end - start for start, end in ranges)


def _overlap(first: list[tuple[int, int]], second: list[tuple[int, int]]) -> int:
    return sum(
        max(0, min(end, other_end) - max(start, other_start))
        for start, end in first
        for other_start, other_end in second
    )


def _without(ranges, holes) -> list[tuple[int, int]]:
    """Les plages moins les trous ; plages et trous triés, sans chevauchement entre eux."""
    found = []
    for start, end in ranges:
        for hole_start, hole_end in holes:
            if hole_end <= start or hole_start >= end:
                continue
            if hole_start > start:
                found.append((start, hole_start))
            start = max(start, hole_end)
        if start < end:
            found.append((start, end))
    return found


def _clipped(ranges: list[tuple[int, int]], now: int | None) -> list[tuple[int, int]]:
    if now is None:
        return ranges
    return [(start, min(end, now)) for start, end in ranges if start < now]


# Journée -------------------------------------------------------------------------------------


def _absent(facts: DayFacts) -> tuple[bool, bool]:
    """Matin et après-midi retirés par l'absence du jour."""
    return (
        facts.absence in (AppointmentSlot.JOURNEE, AppointmentSlot.MATIN),
        facts.absence in (AppointmentSlot.JOURNEE, AppointmentSlot.APRES_MIDI),
    )


def planned_ranges(facts: DayFacts) -> list[tuple[int, int]]:
    """Plages de base du jour, avant l'arrêt à l'instant d'aujourd'hui."""
    if (
        facts.before_start
        or facts.before_tracking
        or facts.holiday
        or facts.closure
        or facts.hours is None
        or not facts.tracked
    ):
        return []
    away_morning, away_afternoon = _absent(facts)
    return facts.hours.limited(
        facts.half_days.morning and not away_morning,
        facts.half_days.afternoon and not away_afternoon,
    ).ranges()


def kind_of(facts: DayFacts) -> tuple[str, str]:
    """Type du jour et son libellé, dans l'ordre de research.md R2."""
    if facts.before_start:
        return BEFORE_START, BEFORE_START_LABEL
    if facts.before_tracking:
        return BEFORE_START, BEFORE_TRACKING_LABEL
    if facts.after_leaving:
        return BEFORE_START, AFTER_LEAVING_LABEL
    if facts.holiday:
        return HOLIDAY, f"Férié · {facts.holiday}"
    if facts.closure:
        return CLOSURE, f"Fermé · {facts.closure}"
    away_morning, away_afternoon = _absent(facts)
    if facts.hours is not None:
        worked = facts.hours.limited(facts.half_days.morning, facts.half_days.afternoon)
        if worked.closed:
            return OFF, OFF_LABEL
        remaining = worked.limited(not away_morning, not away_afternoon)
        half_away = facts.absence if remaining.ranges() != worked.ranges() else ""
    else:
        if facts.half_days.none:
            return OFF, OFF_LABEL
        remaining = None
        half_away = facts.absence
    if facts.absence and (
        facts.absence == AppointmentSlot.JOURNEE or (remaining is not None and remaining.closed)
    ):
        return ABSENCE, facts.absence_label
    if half_away in HALF_ABSENCE:
        return WORK, f"{WORK_LABEL} · {HALF_ABSENCE[half_away]}"
    return WORK, WORK_LABEL


def _items(facts: DayFacts) -> tuple[Item, ...]:
    ordered = sorted(
        facts.entries,
        key=lambda item: (item.start is None, item.start or 0, item.number),
    )
    return (*(Item(item.number, item.text) for item in ordered), *facts.overtime_items)


def count_day(facts: DayFacts) -> DayCount:
    """Journée comptée d'une personne (research.md R2)."""
    kind, label = kind_of(facts)
    planned = planned_ranges(facts)
    base = 0 if facts.future else _length(_clipped(planned, facts.now))
    covered = list(planned)
    if len(planned) == 2:
        covered.append((planned[0][1], planned[1][0]))  # la pause ne compte jamais
    covered = _merged(covered)
    timed = _merged((item.start, item.end) for item in facts.entries if item.start is not None)
    inside = _overlap(timed, planned)
    ranges = () if facts.future else tuple(_clipped(planned, facts.now))
    free = tuple(_without(ranges, timed))
    outside = _length(timed) - _overlap(timed, covered)
    for item in facts.entries:
        if item.start is not None:
            continue
        if not planned or item.outside:
            outside += item.minutes
        else:
            inside += item.minutes
    raw = base + outside + facts.overtime
    total = min(raw, MAX_COUNTED)
    return DayCount(
        day=facts.day,
        kind=kind,
        label=label,
        base=min(base, MAX_COUNTED),
        inside=inside,
        outside=outside,
        overtime=facts.overtime,
        total=total,
        surplus=raw - total,
        items=_items(facts),
        ranges=ranges,
        free=free,
    )


# Semaine, mois -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Totals:
    base: int = 0
    inside: int = 0
    outside: int = 0
    overtime: int = 0
    total: int = 0
    surplus: int = 0

    @property
    def extra(self) -> int:
        return self.total - self.base


def totals(days: Iterable[DayCount]) -> Totals:
    days = list(days)
    return Totals(
        base=sum(day.base for day in days),
        inside=sum(day.inside for day in days),
        outside=sum(day.outside for day in days),
        overtime=sum(day.overtime for day in days),
        total=sum(day.total for day in days),
        surplus=sum(day.surplus for day in days),
    )


def week_days(monday: date) -> list[date]:
    return [monday + timedelta(days=offset) for offset in range(7)]


# Relevé d'une semaine validée (data-model.md, version 1) ----------------------------------


def _day_entry(day: DayCount) -> dict:
    return {
        "day": day.day.isoformat(),
        "kind": day.kind,
        "label": day.label,
        "base": day.base,
        "inside": day.inside,
        "outside": day.outside,
        "overtime": day.overtime,
        "total": day.total,
        "surplus": day.surplus,
        "items": [{"number": item.number, "text": item.text} for item in day.items],
    }


def snapshot(days: list[DayCount], *, hours_set: bool, holidays_known: bool) -> dict:
    """Relevé figé : sept jours, du lundi au dimanche, et les totaux de la semaine."""
    summed = totals(days)
    return {
        "version": SNAPSHOT_VERSION,
        "holidays_known": holidays_known,
        "hours_set": hours_set,
        "days": [_day_entry(day) for day in days],
        "totals": {
            "base": summed.base,
            "outside": summed.outside,
            "overtime": summed.overtime,
            "total": summed.total,
            "extra": summed.extra,
            "surplus": summed.surplus,
        },
    }


def from_snapshot(entry: dict) -> DayCount:
    """Un jour du relevé (version 1 ; une version future devra lire les précédentes). Une base
    gardée avant D-714 se lit avec la même limite que le calcul ; le relevé n'est pas réécrit."""
    return DayCount(
        day=date.fromisoformat(entry["day"]),
        kind=entry["kind"],
        label=entry["label"],
        base=min(int(entry["base"]), MAX_COUNTED),
        inside=int(entry["inside"]),
        outside=int(entry["outside"]),
        overtime=int(entry["overtime"]),
        total=int(entry["total"]),
        surplus=int(entry["surplus"]),
        items=tuple(Item(item["number"], item["text"]) for item in entry.get("items", ())),
    )


def week_summary(name: str, monday: date, days: list[DayCount]) -> str:
    """« <nom>, semaine du 14.12.2026 : 27 h, dont 3 h en plus » (journal)."""
    summed = totals(days)
    return (
        f"{name}, semaine du {monday:%d.%m.%Y} : {hours_text(summed.total)}, "
        f"dont {hours_text(summed.extra)} en plus"
    )
