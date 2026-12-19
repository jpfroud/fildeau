"""Échéances des véhicules (lot F12, spec 019, FR-015, FR-020 à FR-022, data-model.md).

Porte unique des notifications vers ``fleet`` (``FLEET_DOORS``, tests/test_boundaries.py) :
l'état des échéances d'un véhicule, et plus tard les alertes dues. Pour chaque échéance saisie
(service, expertise) : « dépassée » dès le lendemain de sa date, « proche » à 30 jours ou moins
(le jour même compris), sinon « à jour ». L'état du véhicule est celui de la date la plus proche,
qui est aussi la plus grave ; aucune date : « Aucune échéance saisie ».
"""

from dataclasses import dataclass
from datetime import date

from .models import Deadline, Stage, Vehicle

SOON_DAYS = 30
UP_TO_DATE = "À jour"
NO_DEADLINE = "Aucune échéance saisie"
# Teintes des pastilles d'état (core/site.css) : jamais seules, le libellé est écrit à côté.
TONES = {Stage.OVERDUE: "late", Stage.SOON: "warn", "ok": "ok", "none": "off"}


@dataclass(frozen=True)
class DeadlineState:
    """État des échéances d'un véhicule : en mots, avec la date la plus proche."""

    stage: str  # Stage.OVERDUE, Stage.SOON, « ok » ou « none »
    label: str  # « Échéance dépassée », « Échéance proche », « À jour », « Aucune échéance saisie »
    due: date | None  # la date la plus proche des deux
    deadlines: tuple[str, ...]  # échéances à cette date (Deadline), service d'abord

    @property
    def tone(self) -> str:
        return TONES[self.stage]

    @property
    def what(self) -> str:
        """« Service », « Expertise » ou « Service et expertise »."""
        names = [Deadline(deadline).label for deadline in self.deadlines]
        return " et ".join(names).capitalize()


def stage_of(due: date, today: date) -> str:
    """Seuil d'une échéance : dépassée dès le lendemain, proche à 30 jours ou moins."""
    if due < today:
        return Stage.OVERDUE
    if (due - today).days <= SOON_DAYS:
        return Stage.SOON
    return "ok"


def state(vehicle: Vehicle, today: date) -> DeadlineState:
    """État des échéances d'un véhicule (FR-015)."""
    dates = {
        Deadline.SERVICE: vehicle.service_due,
        Deadline.INSPECTION: vehicle.inspection_due,
    }
    entered = {deadline: due for deadline, due in dates.items() if due is not None}
    if not entered:
        return DeadlineState("none", NO_DEADLINE, None, ())
    nearest = min(entered.values())
    deadlines = tuple(deadline for deadline, due in entered.items() if due == nearest)
    stage = stage_of(nearest, today)
    label = Stage(stage).label if stage in Stage.values else UP_TO_DATE
    return DeadlineState(stage, label, nearest, deadlines)
