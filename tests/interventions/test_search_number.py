"""Un numéro d'intervention tapé sans son tiret (recette P43-8, D-692) : « 20260309 » au téléphone,
où le tiret est sur un autre clavier. Le même numéro se trouve dans la recherche générale, dans
« Suivi » et dans « Rattaché à ». Lieux inventés.
"""

import pytest

from apps.documents import places
from tests import factories

from .searches import group, tracking

pytestmark = pytest.mark.django_db


@pytest.fixture
def jobs(bureau):
    """Deux interventions ; le numéro de la première est écrit à la main, il se lit dans l'essai."""
    job, other = factories.intervention(bureau), factories.intervention(bureau)
    type(job).objects.filter(pk=job.pk).update(number="2026-0309")
    type(job).objects.filter(pk=other.pk).update(number="2026-1309")
    job.refresh_from_db()
    return job


@pytest.mark.parametrize(
    "typed", ["2026-0309", "20260309", "0309", "2026 0309", " 20260309 ", "2026030", "2026-030"]
)
def test_the_number_with_or_without_its_dash(login_client, bureau, jobs, typed):
    assert group(bureau, typed) == ["2026-0309"] == tracking(login_client(bureau), typed)


def test_the_number_without_its_dash_and_a_word(login_client, bureau, jobs):
    street = jobs.location.building.street
    assert group(bureau, f"20260309 {street}") == ["2026-0309"]
    assert group(bureau, "20260309 introuvable") == []


@pytest.mark.parametrize("typed", ["2026-0309", "20260309", "2026 0309", "2026-0309 "])
def test_the_whole_number_is_the_intervention(bureau, jobs, typed):
    assert places.exact(bureau, typed) == jobs


@pytest.mark.parametrize("typed", ["0309", "2026030", "202603091", "2026", "0791234567"])
def test_a_piece_of_a_number_designates_nothing(bureau, jobs, typed):
    assert places.exact(bureau, typed) is None


def test_the_field_worker_finds_nothing_by_a_number(bureau, technicien, jobs):
    factories.planned(bureau, [technicien], jobs.created_at.date(), intervention_=jobs)
    assert places.exact(technicien, "20260309") is None
    assert group(technicien, "20260309") == []


def test_a_whole_number_is_not_cut_in_two(login_client, bureau, jobs):
    """Mesure sur dix ans de travaux : « 2016-0001 » trouvait aussi chaque intervention de 2016 dont
    la facture commence par « RE-0001 », plus récentes, et la bonne passait hors de l'écran."""
    client = login_client(bureau)
    for n in range(12):
        other = factories.intervention(bureau, location_=jobs.location)
        type(jobs).objects.filter(pk=other.pk).update(
            number=f"2026-2{n:03d}", status="facturee", invoice_ref=f"RE-0309{n}"
        )
    for typed in ("2026-0309", "20260309"):
        assert group(bureau, typed) == ["2026-0309"] == tracking(client, typed)
    street = jobs.location.building.street
    assert group(bureau, f"2026-0309 {street}") == ["2026-0309"]


def test_a_work_that_names_another_comes_after_it(login_client, bureau, jobs):
    """« Suite de 2026-0309 » se trouve aussi, après l'intervention qui porte ce numéro."""
    after = factories.intervention(bureau, description="Suite de 2026-0309, même colonne")
    for typed in ("2026-0309", " 2026-0309 "):
        assert group(bureau, typed) == ["2026-0309", after.number]
        assert tracking(login_client(bureau), typed) == ["2026-0309", after.number]
