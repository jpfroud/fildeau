"""Le planning d'un jour (lot F12, spec 019, research.md R6, D-313, FR-002) : la carte du jour
montre exactement ce que le planning de l'équipe montre ce jour-là, mêmes règles que la semaine
du bureau. Un lundi fixe ; aucun calendrier de l'entreprise sauf posé ici."""

from datetime import UTC, date, datetime, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.interventions import closures, planning
from apps.interventions.models import Status
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

MONDAY = date(2026, 12, 14)
TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, SATURDAY, SUNDAY = (
    MONDAY + timedelta(days=n) for n in range(1, 7)
)


@pytest.fixture(autouse=True)
def on_monday(monkeypatch):
    # 9 h à Zurich, un lundi.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


@pytest.fixture
def site(bureau, technicien, technicien_b):
    return make.worksite(bureau, name="Villa des Essais", team=[technicien, technicien_b])


def _interventions(found) -> list[tuple[str, str]]:
    return sorted((a.intervention.number, a.worker.username) for a in found.assignments)


def _steps(found) -> list[tuple[str, str]]:
    return sorted((span.step, span.worker.username) for span in found.spans)


def _closed(*days):
    return lambda start, end: closures.ClosedDays(dict.fromkeys(days, "Fermeture"))


def test_each_assignment_whose_appointment_covers_the_day(bureau, technicien, technicien_b):
    both = factories.planned(bureau, [technicien, technicien_b], MONDAY, "matin")
    days = factories.planned(bureau, [technicien_b], MONDAY, "journee", end=WEDNESDAY)
    later = factories.planned(bureau, [technicien], TUESDAY, "apres_midi")
    found = planning.team_day(MONDAY)
    assert found.day == MONDAY
    assert _interventions(found) == sorted(
        [
            (both.number, technicien.username),
            (both.number, technicien_b.username),
            (days.number, technicien_b.username),
        ]
    )
    assert _interventions(planning.team_day(TUESDAY)) == sorted(
        [(days.number, technicien_b.username), (later.number, technicien.username)]
    )
    assert _interventions(planning.team_day(THURSDAY)) == []


def test_never_a_cancelled_intervention_nor_one_left_to_plan(bureau, technicien):
    gone = factories.planned(bureau, [technicien], MONDAY, "matin")
    factories.force_status(gone, Status.ANNULEE)
    factories.intervention(bureau)  # « À planifier », sans rendez-vous
    assert planning.team_day(MONDAY).assignments == ()


@pytest.mark.parametrize("status", list(planning.IN_PLANNING))
def test_every_planning_status_stays_on_the_day(bureau, technicien, status):
    kept = factories.planned(bureau, [technicien], MONDAY, "matin")
    factories.force_status(kept, status)
    assert _interventions(planning.team_day(MONDAY)) == [(kept.number, technicien.username)]


def test_an_intervention_on_a_closed_day_stays_like_on_the_planning(bureau, technicien, site):
    """Le planning montre une intervention posée un jour fermé ou un samedi ; jamais une étape."""
    kept = factories.planned(bureau, [technicien], SATURDAY, "matin")
    make.step(
        site, bureau, label="Pose", start=FRIDAY, end=SUNDAY + timedelta(1), team=[technicien]
    )
    found = planning.team_day(SATURDAY)
    assert (_interventions(found), found.spans) == ([(kept.number, technicien.username)], ())
    holiday = factories.planned(bureau, [technicien], MONDAY, "matin")
    make.step(site, bureau, label="Dépose", start=MONDAY, team=[technicien])
    with closures.use(_closed(MONDAY)):
        found = planning.team_day(MONDAY)
    assert (_interventions(found), found.spans) == ([(holiday.number, technicien.username)], ())


def test_a_step_on_each_shown_row_of_its_team(bureau, technicien, technicien_b, site):
    make.step(site, bureau, label="Dépose", start=MONDAY, end=WEDNESDAY, team=[technicien])
    make.step(site, bureau, label="Pose", start=TUESDAY, team=[technicien, technicien_b])
    assert _steps(planning.team_day(MONDAY)) == [("Dépose", technicien.username)]
    assert _steps(planning.team_day(TUESDAY)) == sorted(
        [
            ("Dépose", technicien.username),
            ("Pose", technicien.username),
            ("Pose", technicien_b.username),
        ]
    )
    assert _steps(planning.team_day(THURSDAY)) == []


def test_a_step_needs_a_row_shown_that_week(bureau, technicien, technicien_b, site):
    """Un intervenant désactivé n'a plus de ligne, sauf s'il est encore affecté dans la semaine :
    son étape suit sa ligne (semaine du bureau)."""
    make.step(site, bureau, label="Dépose", start=MONDAY, team=[technicien_b])
    later = factories.planned(bureau, [technicien_b], THURSDAY, "matin")
    users = get_user_model().objects
    users.filter(pk=technicien_b.pk).update(is_active=False)
    assert _steps(planning.team_day(MONDAY)) == [("Dépose", technicien_b.username)]
    factories.force_status(later, Status.ANNULEE)
    assert planning.team_day(MONDAY).spans == ()
    users.filter(pk=technicien_b.pk).update(is_active=True, is_field_worker=False)
    assert planning.team_day(MONDAY).spans == ()


def test_the_day_is_the_planning_column_of_that_day(bureau, technicien, technicien_b, site):
    """Contrôle croisé : pour chaque jour de la semaine, les interventions des cellules de la
    semaine du bureau et les étapes de la semaine de chaque intervenant montré."""
    factories.planned(bureau, [technicien, technicien_b], MONDAY, "matin")
    factories.planned(bureau, [technicien_b], TUESDAY, "journee", end=THURSDAY)
    factories.planned(bureau, [technicien], SATURDAY, "apres_midi")
    make.step(
        site, bureau, label="Dépose", start=MONDAY - timedelta(3), end=TUESDAY, team=[technicien]
    )
    make.step(site, bureau, label="Pose", start=WEDNESDAY, end=SUNDAY, team=[technicien_b])
    with closures.use(_closed(THURSDAY)):
        week = planning.office_week(MONDAY, today=MONDAY)
        mine = {row.worker.pk: planning.worker_week(row.worker, MONDAY) for row in week.rows}
        for day in week.days:
            found = planning.team_day(day)
            cells = sorted(
                (entry.intervention.number, row.worker.username)
                for row in week.rows
                for cell in row.cells
                if cell.day == day
                for entry in cell
            )
            steps = sorted(
                (card.span.step, row.worker.username)
                for row in week.rows
                for shown in mine[row.worker.pk].days
                if shown.day == day
                for card in shown.sites
            )
            assert (_interventions(found), _steps(found)) == (cells, steps), day
    assert _steps(planning.team_day(WEDNESDAY)) == [("Pose", technicien_b.username)]


def test_the_steps_read_nothing_more_without_a_step(bureau, technicien, django_assert_num_queries):
    """Sans étape ce jour-là, ni horaires, ni jours fermés, ni intervenants ne sont lus : les
    affectations et les étapes du fournisseur seulement."""
    factories.planned(bureau, [technicien], MONDAY, "matin")
    with django_assert_num_queries(2):
        found = planning.team_day(MONDAY)
    assert len(found.assignments) == 1
    assert found.assignments[0].intervention.location.building.street
