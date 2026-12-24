"""Ordre des noms (constat R44-12) : « Écrou » avec les E, comme sur la page « Employés »."""

from datetime import date

import pytest
from django.contrib.auth import get_user_model

from apps.accounts.models import Role
from apps.interventions.planning import name_order, office_week


def _people(*names):
    model = get_user_model()
    return [
        model(username=f"p{i}", first_name="Alix", last_name=name, role=Role.TECHNICIEN)
        for i, name in enumerate(names)
    ]


def test_an_accent_does_not_send_a_name_to_the_end():
    people = _people("Volet", "écrou-Mitigeur", "Flotteur", "Œillet", "Colonne", "Ecrou-Bague")
    assert [person.last_name for person in sorted(people, key=name_order)] == [
        "Colonne",
        "Ecrou-Bague",
        "écrou-Mitigeur",
        "Flotteur",
        "Œillet",
        "Volet",
    ]


@pytest.mark.django_db
def test_the_week_and_the_employees_page_agree():
    """Le planning de la semaine, trié ici, et « Employés », trié par la base : le même ordre."""
    for person in _people("Volet", "Écrou", "Flotteur", "Colonne"):
        person.is_field_worker = True
        person.save()
    listed = get_user_model().objects.order_by("last_name", "first_name", "username")
    rows = [row.worker.last_name for row in office_week(date(2026, 12, 21)).rows]
    assert rows == ["Colonne", "Écrou", "Flotteur", "Volet"]
    assert rows == [person.last_name for person in listed]
