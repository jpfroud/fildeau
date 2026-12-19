"""Numéro « CH-AAAA-NNN » (D-222) : suite propre à chaque année, sans doublon."""

import threading
from datetime import date

import pytest
from django.db import connection

from apps.worksites import services
from apps.worksites.models import WorksiteCounter
from tests.worksites import make

pytestmark = pytest.mark.django_db


def test_numbers_follow_each_year():
    assert services.allocate_number(date(2026, 3, 1)) == "CH-2026-001"
    assert services.allocate_number(date(2026, 12, 31)) == "CH-2026-002"
    assert services.allocate_number(date(2027, 1, 1)) == "CH-2027-001"


def test_beyond_999_the_number_grows():
    WorksiteCounter.objects.create(year=2026, last_number=999)
    assert services.allocate_number(date(2026, 6, 1)) == "CH-2026-1000"


def test_worksite_gets_the_next_number(bureau):
    first = make.worksite(bureau)
    second = make.worksite(bureau, name="Immeuble des Essais")
    year = make.today().year
    assert (first.number, second.number) == (f"CH-{year}-001", f"CH-{year}-002")


@pytest.mark.django_db(transaction=True)
def test_two_allocations_at_once_get_two_numbers():
    found, errors = [], []
    barrier = threading.Barrier(2)

    def allocate():
        try:
            barrier.wait()
            found.append(services.allocate_number(date(2026, 5, 4)))
        except Exception as error:  # noqa: BLE001 — l'erreur est vérifiée après
            errors.append(error)
        finally:
            connection.close()

    threads = [threading.Thread(target=allocate) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sorted(found) == ["CH-2026-001", "CH-2026-002"]
