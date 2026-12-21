"""Fixtures des tests des tableaux (lot F15, spec 021). Comptes et données fictifs.

Comme ceux du planning et des chantiers, ces tests tournent sans calendrier de l'entreprise
(aucun jour férié ni fermeture) sauf quand ils en posent un eux-mêmes (``closures.use``).
"""

from datetime import date, time

import pytest
from django.utils import timezone

from apps.interventions import closures
from apps.staff import holidays as staff_holidays
from apps.timesheets.models import WeekValidation
from apps.worksites import hours
from tests import factories
from tests.tables import make
from tests.tables.trial import trial  # noqa: F401  (tableau d.essai, tests/tables/trial.py)
from tests.timesheets.conftest import entered, hours_entry, set_company_hours


@pytest.fixture(autouse=True)
def _no_company_calendar():
    with closures.use():
        yield


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def boss(login_client, direction):
    return login_client(direction)


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


@pytest.fixture
def sites(bureau, technicien, technicien_b):
    """Les six chantiers fictifs du tableau « Chantiers », avec des heures d'essai."""
    found = make.table_sites(bureau, technicien, technicien_b)
    minutes = {getattr(found, name).pk: value for name, value in make.SITE_MINUTES.items()}
    with hours.use(make.FixedHours(minutes)):
        yield found


@pytest.fixture
def team_hours(monkeypatch, direction, technicien, technicien_b):
    """Deux personnes suivies, horaires 07:30–12:00 et 13:00–16:30 en semaine, canton de
    Genève, le lundi 21.12.2026 à 8 h : Tom a 2 h de nuit le 10 novembre et 3 h le 2 décembre ;
    ses semaines du 2 et du 30 novembre sont validées (celle du 30 compte dans les deux mois)."""
    monkeypatch.setattr(timezone, "now", lambda: make.HOURS_NOW)
    set_company_hours()
    staff_holidays.save_settings(canton="GE", observed=[], actor=direction)
    for person in (technicien, technicien_b):
        entered(person)
    job = factories.intervention(direction)
    for day, end in ((date(2026, 11, 10), time(22)), (date(2026, 12, 2), time(23))):
        hours_entry(job, technicien, day, time(20), end)
    for monday in (date(2026, 11, 2), date(2026, 11, 30)):
        WeekValidation.objects.create(
            worker=technicien, monday=monday, validated_by=direction, snapshot={"days": []}
        )
