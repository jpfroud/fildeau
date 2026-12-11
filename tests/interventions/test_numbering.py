"""Numéro unique et lisible : année et numéro d'ordre (FR-021)."""

import threading
from datetime import UTC, date, datetime

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.interventions import services
from apps.interventions.models import InterventionCounter


@pytest.mark.django_db
def test_numbers_follow_each_other_within_a_year():
    assert services.allocate_number(date(2026, 12, 12)) == "2026-0001"
    assert services.allocate_number(date(2026, 12, 13)) == "2026-0002"
    assert services.allocate_number(date(2027, 1, 1)) == "2027-0001"
    assert InterventionCounter.objects.get(year=2026).last_number == 2


@pytest.mark.django_db
def test_number_grows_beyond_four_digits():
    InterventionCounter.objects.create(year=2026, last_number=9999)
    assert services.allocate_number(date(2026, 6, 1)) == "2026-10000"


@pytest.mark.django_db
def test_year_is_the_local_date_in_zurich(monkeypatch):
    # 31 décembre 2026 à 23 h 30 UTC = 1er janvier 2027 à 0 h 30 à Zurich.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 31, 23, 30, tzinfo=UTC))
    assert services.allocate_number() == "2027-0001"


@pytest.mark.django_db(transaction=True)
def test_simultaneous_creations_get_distinct_numbers():
    barrier = threading.Barrier(2)
    numbers, errors = [], []

    def allocate():
        try:
            barrier.wait(timeout=10)
            with transaction.atomic():
                numbers.append(services.allocate_number(date(2026, 3, 1)))
        except Exception as error:  # remonté par l'assertion ci-dessous
            errors.append(error)
        finally:
            connection.close()

    threads = [threading.Thread(target=allocate) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    assert sorted(numbers) == ["2026-0001", "2026-0002"]
