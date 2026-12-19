"""Garde des semaines validées (lot F6, T012 ; D-266, research.md R3).

Elle verrouille d'un coup les comptes concernés, par clé croissante, puis refuse un jour d'une
semaine validée en nommant la personne et la semaine. Aucune ``IntegrityError`` attrapée.
"""

from datetime import date, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.interventions import timekeeping
from apps.timesheets import guard
from apps.timesheets.models import WeekValidation

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)


def validate(person, author, monday=MONDAY):
    return WeekValidation.objects.create(
        worker=person, monday=monday, validated_by=author, snapshot={"version": 1, "days": []}
    )


def test_an_open_week_passes(technicien, technicien_b):
    assert guard.check_open([technicien.pk, technicien_b.pk], [MONDAY]) is None


def test_a_validated_week_is_refused_with_the_person_and_the_week(technicien, direction, bureau):
    validate(technicien, direction)
    with pytest.raises(ValidationError) as refused:
        guard.check_open([technicien.pk], [MONDAY + timedelta(days=3)], actor=bureau)
    assert refused.value.messages == [
        "La semaine du 14 au 20.12.2026 de Tom Terrain est validée : rien n'est enregistré. "
        "La Direction doit d'abord la rouvrir."
    ]


def test_for_oneself_the_message_says_how_to_ask_for_a_correction(technicien, direction):
    validate(technicien, direction)
    with pytest.raises(ValidationError, match="Demandez une correction depuis « Mes heures »"):
        guard.check_open([technicien.pk], [MONDAY], actor=technicien)


def test_one_validated_person_refuses_the_whole_writing(technicien, technicien_b, direction):
    validate(technicien_b, direction)
    with pytest.raises(ValidationError, match="Lou Lavabo"):
        guard.check_open([technicien.pk, technicien_b.pk], [MONDAY])


def test_a_reopened_week_and_other_weeks_pass(technicien, direction):
    WeekValidation.objects.filter(pk=validate(technicien, direction).pk).update(
        reopened_at=timezone.now(), reopened_by=direction
    )
    validate(technicien, direction, monday=MONDAY + timedelta(days=7))
    guard.check_open([technicien.pk], [MONDAY, MONDAY - timedelta(days=1)])
    with pytest.raises(ValidationError, match="du 21 au 27.12.2026"):
        guard.check_open([technicien.pk], [MONDAY, MONDAY + timedelta(days=7)])


def test_the_accounts_are_locked_together_in_key_order(technicien, technicien_b):
    with CaptureQueriesContext(connection) as captured:
        guard.check_open([technicien_b.pk, technicien.pk], [MONDAY])
    locks = [query["sql"] for query in captured if "FOR UPDATE" in query["sql"]]
    assert len(locks) == 1
    assert 'FOR UPDATE OF "accounts_user"' in locks[0] and "ORDER BY" in locks[0]
    assert "JOIN" not in locks[0]


@pytest.mark.parametrize(
    ("monday", "text"),
    [
        (date(2026, 12, 14), "du 14 au 20.12.2026"),
        (date(2026, 11, 30), "du 30.11 au 06.12.2026"),
        (date(2026, 12, 28), "du 28.12.2026 au 03.01.2027"),
    ],
)
def test_week_span(monday, text):
    assert guard.week_span(monday) == text


def test_the_guard_is_what_the_planning_calls(technicien, direction):
    validate(technicien, direction)
    with pytest.raises(ValidationError):
        timekeeping.check_open([technicien.pk], [MONDAY], actor=direction)
