"""Fixtures des tests des employés, des congés et des jours fériés (spec 010).

Comptes et données fictifs uniquement. Le calendrier réel des jours fériés est inscrit au
planning au démarrage (``StaffConfig.ready``) : ces tests le gardent.
"""

from datetime import date, timedelta

import pytest
from django.utils import timezone

from apps.staff import holidays


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def geneva(direction):
    """Canton de Genève choisi par la Direction, tous ses jours fériés observés."""
    holidays.save_settings(canton="GE", observed=[], actor=direction)
    return "GE"


def next_monday(after: date | None = None) -> date:
    """Un lundi à venir (au moins dans une semaine) : jamais un jour passé."""
    day = (after or timezone.localdate()) + timedelta(days=7)
    return day - timedelta(days=day.weekday())


@pytest.fixture
def monday() -> date:
    return next_monday()


def leave_data(start: date, end: date | None = None, *, kind="vacances", period="journee"):
    return {
        "kind": kind,
        "start_date": start,
        "end_date": end or start,
        "period": period,
        "note": "",
    }
