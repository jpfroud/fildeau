"""Visite d'entretien en retard (constat R08-10, D-780) : elle se voit en tête de « À planifier »,
sur sa fiche et parmi les échéances du tableau de bord, sans aucune alerte de plus."""

import re
from datetime import UTC, date, datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.interventions import overdue
from apps.interventions.models import Intervention, Kind, Status
from apps.notifications.models import Notification
from apps.worksites.provider import deadlines
from tests import factories
from tests.worksites import make

pytestmark = pytest.mark.django_db

TODAY = date(2027, 2, 12)
LATE = date(2027, 1, 31)


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    now = datetime(2027, 2, 12, 8, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _visit(bureau, due, subject="Contrôle annuel fictif", **extra):
    return factories.intervention(
        bureau, kind=Kind.ENTRETIEN, due_date=due, subject=subject, **extra
    )


def _aged(intervention, days):
    Intervention.objects.filter(pk=intervention.pk).update(
        created_at=timezone.now() - timedelta(days=days)
    )
    return intervention


def test_late_visits_come_after_the_urgent_ones(office, bureau):
    oldest = _aged(factories.intervention(bureau), 90)
    urgent = factories.intervention(bureau, priority="urgent")
    march, january = _visit(bureau, TODAY - timedelta(days=1)), _visit(bureau, LATE)
    not_yet = _visit(bureau, TODAY)
    page = office.get(reverse("interventions:list"))
    shown = [item.pk for item in page.context["page"].object_list]
    assert shown == [item.pk for item in (urgent, january, march, oldest, not_yet)]
    assert "puis les entretiens en retard" in page.content.decode()


def test_the_list_and_the_sheet_say_it(office, bureau):
    late, on_time = _visit(bureau, LATE), _visit(bureau, TODAY)
    page = office.get(reverse("interventions:list")).content.decode()
    # La carte du téléphone et la rangée du bureau.
    assert page.count("Échéance dépassée : 31.01.2027") == 2
    assert page.count("Échéance le 12.02.2027") == 2
    assert "Échéance le 31.01.2027" not in page
    sheet = office.get(reverse("interventions:detail", args=[late.number])).content.decode()
    assert '<span class="status status--overdue">Échéance dépassée : 31.01.2027</span>' in sheet
    sheet = office.get(reverse("interventions:detail", args=[on_time.number])).content.decode()
    assert "Échéance dépassée" not in sheet


@pytest.mark.parametrize("status", [s for s in Status if s != Status.A_PLANIFIER])
def test_a_visit_planned_or_closed_is_not_late(bureau, status):
    """Avec un rendez-vous, la règle de toutes : « Date passée » (D-440)."""
    visit = _visit(bureau, LATE)
    dates = {}
    if status in (Status.PLANIFIEE, Status.EN_COURS):
        dates = {"appointment_start_date": TODAY, "appointment_end_date": TODAY}
        dates["appointment_slot"] = "matin"
    factories.force_status(visit, status, **dates)
    visit.refresh_from_db()
    assert not overdue.is_late_visit(visit)
    assert not Intervention.objects.filter(overdue.late_visit()).exists()


def test_the_day_is_the_swiss_one(bureau, monkeypatch):
    """Échéance du 31.01 : encore à l'heure à 23 h 59, en retard à minuit, heure suisse."""
    visit = _visit(bureau, LATE)
    for moment, late in (
        (datetime(2027, 1, 31, 22, 59, tzinfo=UTC), False),
        (datetime(2027, 1, 31, 23, 0, tzinfo=UTC), True),
    ):
        monkeypatch.setattr(timezone, "now", lambda now=moment: now)
        assert overdue.is_late_visit(visit) is late
        assert Intervention.objects.filter(overdue.late_visit()).exists() is late


# Tableau de bord ----------------------------------------------------------------------------


def _block(office) -> str:
    page = office.get(reverse("home")).content.decode()
    block = page[page.index('id="echeances"') :]
    return block[: block.index("</section>")]


def test_the_dashboard_shows_one_late_visit(office, bureau):
    visit = _visit(bureau, LATE, "Contrôle de la chaudière fictive")
    _visit(bureau, TODAY, "Pas encore en retard")
    block = _block(office)
    assert "Entretien – Contrôle de la chaudière fictive" in block and "En retard" in block
    assert f'href="{reverse("interventions:detail", args=[visit.number])}"' in block
    assert "31.01.2027" in block and "Pas encore en retard" not in block


def test_several_late_visits_take_one_line_only(office, bureau):
    """Trois lignes en tout sur le tableau de bord (D-207) : les visites en retard ne chassent
    jamais les chantiers ; leur ligne mène à « À planifier », où elles sont en tête."""
    site = make.worksite(bureau, name="Villa Fictive")
    make.step(site, bureau, label="Étape", start=TODAY, end=TODAY + timedelta(days=3))
    for days in range(4):
        _visit(bureau, LATE + timedelta(days=days))
    block = _block(office)
    assert "4 entretiens à planifier" in block and "31.01.2027" in block
    assert f'href="{reverse("interventions:list")}"' in block
    assert len(re.findall(r"<li", block)) == 2 and "Villa Fictive" in block


def test_the_deadlines_read_the_same_for_one_and_ten(
    bureau, django_assert_num_queries, django_assert_max_num_queries
):
    _visit(bureau, LATE)
    with django_assert_max_num_queries(3) as few:
        assert len(deadlines(TODAY)) == 1
    for _ in range(9):
        _visit(bureau, LATE)
    with django_assert_num_queries(len(few.captured_queries)):
        assert len(deadlines(TODAY)) == 1


def test_no_alert_is_sent_for_it(office, bureau, direction):
    _visit(bureau, LATE)
    office.get(reverse("home"))
    office.get(reverse("interventions:list"))
    assert not Notification.objects.exists()


def test_a_worker_sees_none_of_it(login_client, bureau, technicien):
    visit = _visit(bureau, LATE, "Contrôle de la chaudière fictive")
    client = login_client(technicien)
    assert "chaudière fictive" not in client.get(reverse("home")).content.decode()
    assert client.get(reverse("interventions:list")).status_code == 403
    assert client.get(reverse("field:detail", args=[visit.number])).status_code == 404
