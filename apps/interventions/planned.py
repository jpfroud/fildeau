"""Travaux prévus d'une personne entre deux dates (recette R46-1, R28-7, R46-4 ; D-648).

Les étapes de chantier de son équipe, lues par ``sites.provider`` sans importer les chantiers
(tests/test_boundaries.py) : une ligne par étape, ses jours dans la période et sa page. Sert à
l'avertissement d'une absence ou d'un congé (``absences``), à côté des interventions et des
rendez-vous ; le planning, les alertes et le départ d'un employé peuvent s'en servir aussi.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from django.utils import timezone

from . import sites


@dataclass(frozen=True)
class Work:
    """Un travail prévu : ce qu'il est (« l'étape « … » du chantier … »), ses jours, sa page."""

    label: str
    days: tuple[date, ...]
    url: str


def site_steps(worker, start: date, end: date) -> list[Work]:
    """Ses étapes de chantier qui touchent la période, dans l'ordre des dates."""
    found = []
    for span in sites.provider().spans(start, end, worker=worker, today=timezone.localdate()):
        first, last = max(start, span.start), min(end, span.end)
        days = tuple(first + timedelta(days=number) for number in range((last - first).days + 1))
        if days:
            found.append(Work(f"l'étape « {span.step} » du chantier {span.number}", days, span.url))
    return found
