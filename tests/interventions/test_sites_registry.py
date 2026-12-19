"""Registre des chantiers du planning (lot F5, D-225, research.md R1) : sans fournisseur, le
planning garde ses règles d'avant le lot (FR-025) ; un seul fournisseur inscrit."""

from datetime import date

import pytest

from apps.interventions import sites
from apps.worksites.provider import PROVIDER


def test_worksites_app_registers_its_provider():
    assert sites.provider() is PROVIDER


def test_without_provider_nothing_comes_from_worksites():
    with sites.use():
        found = sites.provider()
        assert found is sites.EMPTY
        assert found.spans(date(2026, 1, 1), date(2026, 12, 31), today=date(2026, 6, 1)) == []
        office = found.office(date(2026, 6, 1))
        assert not office.active and office.running == 0 and office.deadlines_box is None
        assert found.field(None, date(2026, 6, 1)) == sites.FieldSites()
    assert sites.provider() is PROVIDER


def test_one_provider_at_a_time():
    first, second = object(), object()
    with sites.use():
        assert sites.register(first) is first
        sites.register(second)
        sites.register(second)
        assert sites.provider() is second
    assert sites.provider() is PROVIDER


@pytest.mark.parametrize(("position", "total"), [(2, 3), (1, 1)])
def test_span_texts(position, total):
    span = sites.SiteSpan(
        key=1,
        worker_id=1,
        start=date(2026, 12, 14),
        end=date(2026, 12, 16),
        worksite="Villa des Essais",
        step="Gros œuvre",
        number="CH-2026-001",
        place="Chemin des Essais 1, Testville",
        url="/chantiers/CH-2026-001/",
        position=position,
        total=total,
    )
    assert span.label == "Villa des Essais – Gros œuvre"
    assert span.title == "Chantier Villa des Essais – Gros œuvre"
    assert span.rank == f"Étape {position} sur {total}"
