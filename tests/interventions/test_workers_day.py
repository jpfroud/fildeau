"""Journée de chacun (spéc. 023, US2) : lecture du jour, lignes sans motif, fragment, droits.

Comptes et données fictifs (factories).
"""

from datetime import date

import pytest

from apps.interventions import agenda

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-12-21", date(2026, 12, 21)),
        ("2026-02-30", None),  # jour impossible
        ("21.12.2026", None),  # autre écriture
        ("1999-12-21", None),  # hors des années du planning
        ("", None),
        (None, None),
        (["2026-12-21"], None),
    ],
)
def test_parse_day_keeps_only_a_valid_day(value, expected):
    assert agenda.parse_day(value) == expected


def test_day_from_still_falls_back_to_today():
    assert agenda.day_from("faux", today=date(2026, 12, 22)) == date(2026, 12, 22)
    assert agenda.day_from("2026-12-21", today=date(2026, 12, 22)) == date(2026, 12, 21)
