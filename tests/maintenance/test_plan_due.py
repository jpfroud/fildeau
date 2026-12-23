"""« Planifier » la demande d'un entretien : son échéance sous les yeux (R08-9, D-780). Données
fictives."""

from datetime import date

import pytest
from django.urls import reverse

from apps.interventions.models import Intervention, Status
from tests import factories, pages

pytestmark = pytest.mark.django_db

AFTER = "Le jour choisi est après l'échéance."


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def visit(bureau, today):
    """Une demande d'entretien pour le 10.09.2027 ; ``today`` : l'été d'avant."""
    return factories.intervention(
        bureau, subject="Contrôle d'essai", kind="entretien", due_date=date(2027, 9, 10)
    )


def _page(client, intervention) -> str:
    url = reverse("interventions:plan", args=[intervention.number])
    return pages.as_read(client.get(url).content.decode())


def _chosen(client, day: str, **query) -> str:
    """Ce que la page reçoit quand le premier jour change."""
    url = reverse("interventions:workers_day")
    return pages.as_read(client.get(url, {"start_date": day, **query}).content.decode())


def test_the_due_date_is_above_the_days(office, visit):
    page = _page(office, visit)
    line = page[page.index('id="plan-due"') : page.index('name="start_date"')]
    assert "Entretien" in line and "Échéance le 10.09.2027" in line
    assert AFTER not in page


@pytest.mark.parametrize(
    ("day", "after"), [("2027-09-09", False), ("2027-09-10", False), ("2027-09-11", True)]
)
def test_a_day_after_it_is_said_as_soon_as_chosen(office, visit, day, after):
    fragment = _chosen(office, day, intervention=visit.number)
    assert 'id="plan-due"' in fragment and 'hx-swap-oob="innerHTML"' in fragment
    assert "Échéance le 10.09.2027" in fragment
    assert (AFTER in fragment) is after


def test_no_day_or_a_wrong_one_says_nothing(office, visit):
    for day in ("", "demain"):
        assert AFTER not in _chosen(office, day, intervention=visit.number)


def test_nothing_is_forbidden(office, visit, technicien):
    data = {
        "version": visit.version,
        "start_date": "2027-09-20",
        "slot": "matin",
        "workers": [technicien.pk],
    }
    office.post(reverse("interventions:plan", args=[visit.number]), data)
    visit.refresh_from_db()
    assert visit.status == Status.PLANIFIEE and visit.appointment_start_date == date(2027, 9, 20)
    # Déplacée plus tard : la page redit les deux.
    page = _page(office, visit)
    assert "Échéance le 10.09.2027" in page and AFTER in page


def test_a_late_visit_says_it_once(office, visit):
    """Échéance déjà passée : tous les jours sont après, la phrase n'apprendrait rien."""
    Intervention.objects.filter(pk=visit.pk).update(due_date=date(2027, 6, 30))
    assert "Échéance dépassée : 30.06.2027" in _page(office, visit)
    fragment = _chosen(office, "2027-08-02", intervention=visit.number)
    assert "Échéance dépassée : 30.06.2027" in fragment and AFTER not in fragment


def test_an_ordinary_request_has_no_due_date(office, bureau, today):
    plain = factories.intervention(bureau)
    assert "plan-due" not in _page(office, plain)
    assert "plan-due" not in _chosen(office, "2027-09-20", intervention=plain.number)
    assert "plan-due" not in _chosen(office, "2027-09-20")  # « Nouvelle intervention »


def test_the_field_does_not_plan(login_client, technicien, visit):
    client = login_client(technicien)
    assert client.get(reverse("interventions:plan", args=[visit.number])).status_code == 403
    query = {"start_date": "2027-09-20", "intervention": visit.number}
    assert client.get(reverse("interventions:workers_day"), query).status_code == 403
