"""Heures d'un travail, une ligne par jour et par personne (recette R14-4, D-764).

Comme le PDF du rapport (``apps.exports.report._hours``) : « lundi 04.01 · Démo Technicien ·
7 h 35 », le total du jour en tête, les morceaux en petit dessous (« 07:55–12:00 ·
13:00–16:30 »). Au bureau (fiche) et au téléphone (rapport, « Heures saisies ») ; rien n'est
lu ici, les lignes viennent de l'appelant, déjà dans l'ordre (jour, personne, début).
"""

from dataclasses import dataclass, field
from datetime import date

from apps.core.durations import duration_label

from .planning import short_date


@dataclass
class DayHours:
    day: date
    worker: str
    minutes: int = 0
    # (morceau, ligne d'origine) : « 07:55–12:00 », ou « 1 h 30 » pour une durée seule.
    pieces: list = field(default_factory=list)

    @property
    def day_label(self) -> str:
        return short_date(self.day)

    @property
    def total(self) -> str:
        return duration_label(self.minutes)

    @property
    def spans(self) -> list[str]:
        """Les morceaux à écrire en petit : aucun pour une seule durée, déjà le total."""
        labels = [label for label, _item in self.pieces]
        return [] if labels == [self.total] else labels

    @property
    def items(self) -> list:
        return [item for _label, item in self.pieces]

    @property
    def entered_by(self) -> str:
        """« Saisi par » des lignes d'heures, chacun une fois."""
        names = (item.entered_by.display_name for item in self.items if hasattr(item, "entered_by"))
        return ", ".join(dict.fromkeys(names))

    @property
    def added_after(self) -> bool:
        """Lignes d'heures qu'aucun passage ne couvre (« Ajouté après le dernier passage »)."""
        return any(getattr(item, "visit_id", 0) is None for item in self.items)


def piece(start, end, minutes) -> str:
    """« 07:55–12:00 » ; la durée seule (« 1 h 30 ») sans heures."""
    if not start:
        return duration_label(minutes)
    if hasattr(start, "strftime"):
        start, end = f"{start:%H:%M}", f"{end:%H:%M}"
    return f"{start}–{end}"


def group(rows) -> list[DayHours]:
    """``rows`` : (jour, nom, début, fin, minutes, ligne, clé) ; la clé sépare deux lignes du
    même jour et de la même personne (« Ajouté après le dernier passage », comme le PDF)."""
    days: dict[tuple, DayHours] = {}
    for day, worker, start, end, minutes, item, key in rows:
        row = days.setdefault((day, worker, key), DayHours(day, worker))
        row.minutes += minutes
        row.pieces.append((piece(start, end, minutes), item))
    return list(days.values())


def from_entries(entries, name_order) -> list[DayHours]:
    """Lignes d'heures (``TimeEntry``) : par jour, personne et début ; une saisie faite après
    le dernier passage (sans passage) a sa propre ligne."""
    ordered = sorted(
        entries,
        key=lambda entry: (
            entry.day,
            name_order(entry.worker),
            entry.worker_id,
            entry.start_time is None,
            f"{entry.start_time:%H:%M}" if entry.start_time else "",
            entry.pk,
        ),
    )
    return group(
        (
            entry.day,
            entry.worker.display_name,
            entry.start_time,
            entry.end_time,
            entry.minutes,
            entry,
            (entry.worker_id, entry.visit_id is None),
        )
        for entry in ordered
    )
