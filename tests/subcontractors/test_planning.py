"""Planning du bureau avec les sous-traitants (spec 018, T044 ; R8, FR-029).

Semaine et tableau de bord : une ligne par sous-traitant qui a une étape dans la semaine,
après les employés, triée par nom, son entreprise avec son nom, la barre de l'étape aux bons
jours ; aucune ligne sans étape. Mois et jour : les sous-traitants après les employés, avec
leur entreprise. Une lecture de plus au plus ; lignes des techniciens inchangées. Données
fictives.
"""

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.interventions import agenda, planning
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture
def monday():
    """Lundi de la semaine prochaine : l'étape tient du lundi au mercredi."""
    return planning.monday_of(make.today()) + timedelta(days=7)


@pytest.fixture
def noa(firm):
    return factories.subcontractor(firm, first_name="Noa", last_name="Essai")


@pytest.fixture
def site(bureau, technicien, monday):
    site = make.worksite(bureau, name="Villa Une")
    make.step(site, bureau, label="Colonnes", start=monday, end=monday, team=[technicien])
    return site


def with_steps(site, bureau, monday, people):
    for person in people:
        make.step(
            site,
            bureau,
            label=f"Carrelage {person.first_name}",
            start=monday,
            end=monday + timedelta(days=2),
            team=[person],
        )


def kinds(rows) -> list[bool]:
    return [row.worker.is_subcontractor for row in rows]


def test_a_line_per_subcontractor_with_a_step_after_the_employees(
    bureau, technicien, technicien_b, subcontractor, noa, firm, site, monday
):
    with_steps(site, bureau, monday, [subcontractor, noa])
    week = planning.office_week(monday)
    assert kinds(week.rows) == sorted(kinds(week.rows))
    theirs = [row for row in week.rows if row.worker.is_subcontractor]
    assert [row.worker for row in theirs] == [noa, subcontractor]
    for row in theirs:
        assert row.note == firm.name
        [bar] = row.bars
        assert bar.site.step == f"Carrelage {row.worker.first_name}"
        assert (bar.start, bar.before, bar.after) == (1, False, False)
        assert bar.span >= 6  # trois jours, en demi-journées
    employees = [row.worker for row in week.rows if not row.worker.is_subcontractor]
    assert {technicien, technicien_b} <= set(employees)


def test_a_week_without_his_step_has_no_line_for_him(bureau, subcontractor, site, monday):
    with_steps(site, bureau, monday, [subcontractor])
    for other in (monday - timedelta(days=7), monday + timedelta(days=7)):
        assert not any(row.worker.is_subcontractor for row in planning.office_week(other).rows)


def test_a_step_on_closed_days_only_shows_closed_on_his_line(bureau, subcontractor, site, monday):
    """Étape du samedi au dimanche : aucun jour ouvré (D-271) ; elle reste au planning sur ses
    jours, « Fermé », à déplacer (recette R28-2, D-629), au lieu de disparaître."""
    saturday = monday + timedelta(days=5)
    make.step(
        site,
        bureau,
        label="Week-end",
        start=saturday,
        end=saturday + timedelta(1),
        team=[subcontractor],
    )
    [row] = [row for row in planning.office_week(monday).rows if row.worker.is_subcontractor]
    assert [(bar.site.step, bar.closed) for bar in row.bars if bar.site] == [("Week-end", True)]


def test_employee_lines_are_unchanged_and_reads_grow_by_one_at_most(
    bureau, subcontractor, noa, site, monday
):
    def measured():
        with CaptureQueriesContext(connection) as queries:
            week = planning.office_week(monday)
        rows = [(row.worker.pk, len(row.bars)) for row in week.rows]
        return rows, len(queries)

    planning.office_week(monday)  # couleurs attribuées une fois pour toutes
    before, reads = measured()
    with_steps(site, bureau, monday, [subcontractor, noa])
    planning.office_week(monday)
    after, more = measured()
    assert after[: len(before)] == before
    assert more - reads <= 1


def test_the_week_shows_his_name_and_company(
    login_client, bureau, subcontractor, firm, site, monday
):
    with_steps(site, bureau, monday, [subcontractor])
    week = login_client(bureau).get(reverse("planning:week"), {"semaine": monday.isoformat()})
    page = week.content.decode()
    assert subcontractor.display_name in page and f"({firm.name})" in page
    assert "Carrelage Sam" in page


def test_the_dashboard_week_lists_him_when_his_step_is_this_week(
    login_client, bureau, subcontractor, firm
):
    monday = planning.monday_of(make.today())
    site = make.worksite(bureau, name="Villa Deux")
    make.step(site, bureau, label="Carrelage", start=monday, end=monday + timedelta(days=4))
    make.step(
        site,
        bureau,
        label="Faïence",
        start=monday,
        end=monday + timedelta(days=4),
        team=[subcontractor],
    )
    dashboard = login_client(bureau).get(reverse("home")).content.decode()
    assert subcontractor.display_name in dashboard
    assert f"({firm.name})" in dashboard


def test_the_month_and_the_day_put_him_after_the_employees_with_his_company(
    bureau, technicien, subcontractor, firm, site, monday
):
    with_steps(site, bureau, monday, [subcontractor])
    month = agenda.month(monday.replace(day=1))
    legend = [marker.worker for marker in month.legend]
    assert legend[-1] == subcontractor and technicien in legend
    assert month.legend[-1].note == firm.name
    view = agenda.day(monday)
    workers = [worker.marker.worker for worker in view.workers]
    assert workers[-1] == subcontractor and technicien in workers
    assert view.workers[-1].marker.note == firm.name
