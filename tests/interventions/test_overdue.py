"""« Date passée » (N-B1, décision 24 du plan commun, D-440) : une intervention « Planifiée » ou
« En cours » dont le dernier jour du rendez-vous est avant aujourd'hui. Un seul calcul pour les
listes, la fiche, le filtre « État » du suivi et le nombre du tableau de bord. Données fictives.
"""

from datetime import date, timedelta

import pytest

from apps.interventions import overdue, planning, tracking
from apps.interventions.models import Intervention, Status
from tests import factories

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 22)
YESTERDAY = TODAY - timedelta(days=1)
PILL = '<span class="status status--overdue">Date passée</span>'


@pytest.fixture(autouse=True)
def geneva_today(monkeypatch):
    """Aujourd'hui à Genève : le mardi 22.12.2026."""
    monkeypatch.setattr(planning, "today", lambda: TODAY)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _job(bureau, worker, *, start, end=None, status=Status.PLANIFIEE):
    job = factories.planned(bureau, [worker], start, end=end)
    if status != Status.PLANIFIEE:
        factories.force_status(job, status)
    job.refresh_from_db()
    return job


@pytest.mark.parametrize(
    ("start", "end", "status", "late"),
    [
        (YESTERDAY, None, Status.PLANIFIEE, True),
        (TODAY - timedelta(days=3), YESTERDAY, Status.EN_COURS, True),
        # Aujourd'hui n'est pas passé, même pour un rendez-vous de plusieurs jours.
        (TODAY, None, Status.PLANIFIEE, False),
        (TODAY - timedelta(days=2), TODAY, Status.EN_COURS, False),
        # Les autres états ne sont jamais « Date passée ».
        (YESTERDAY, None, Status.A_PLANIFIER, False),
        (YESTERDAY, None, Status.A_POURSUIVRE, False),
        (YESTERDAY, None, Status.TERMINEE, False),
        (YESTERDAY, None, Status.ANNULEE, False),
    ],
)
def test_the_rule_and_its_query_agree(bureau, technicien, start, end, status, late):
    job = _job(bureau, technicien, start=start, end=end, status=status)
    assert overdue.is_overdue(job) is late
    assert overdue.of(Intervention.objects.filter(pk=job.pk)).exists() is late


def test_without_an_appointment_never_late(bureau):
    job = factories.intervention(bureau)
    assert not overdue.is_overdue(job)
    assert not overdue.of(Intervention.objects.all()).exists()


def test_the_state_filter_follows_en_cours():
    values = [value for value, _ in tracking.STATES]
    assert values.index(overdue.STATE) == values.index(Status.EN_COURS) + 1
    assert dict(tracking.STATES)[overdue.STATE] == "Date passée"


def test_the_state_filter_lists_only_late_work(office, bureau, technicien):
    late = _job(bureau, technicien, start=TODAY - timedelta(days=2))
    today = _job(bureau, technicien, start=TODAY)
    done = _job(bureau, technicien, start=TODAY - timedelta(days=2), status=Status.TERMINEE)
    page = office.get("/suivi/", {"etat": overdue.STATE}).content.decode()
    assert late.number in page
    assert today.number not in page and done.number not in page
    assert '<option value="date_passee" selected>Date passée</option>' in page


def test_the_dashboard_link_opens_that_filter(office, bureau, technicien):
    late = _job(bureau, technicien, start=YESTERDAY)
    assert overdue.list_url() == "/suivi/?etat=date_passee"
    assert late.number in office.get(overdue.list_url()).content.decode()


@pytest.mark.parametrize(
    ("page", "shown"),
    [
        # « Demandes » ne montre plus ce qui est planifié (décision 27) : pas de pastille à y voir.
        ("/interventions/{}/", 1),
        ("/interventions/{}/planifier/", 1),
        # La ligne de contexte sous le titre ; plus de carte « Statut » qui la redit (R-23).
        ("/interventions/{}/statut/", 1),
        # La carte (téléphone, tablette) et la rangée du bureau.
        ("/suivi/", 2),
    ],
)
def test_the_pill_shows_beside_each_state(office, bureau, technicien, page, shown):
    late = _job(bureau, technicien, start=YESTERDAY)
    body = office.get(page.format(late.number)).content.decode()
    assert body.count(PILL) == shown


def test_the_pill_shows_in_the_history_of_a_requester(office, bureau, technicien):
    """Décision 24 (liste t1 n° 21) : partout le même calcul, au bureau aussi dans l'historique
    d'un client ou d'une régie : la carte et la rangée."""
    late = _job(bureau, technicien, start=YESTERDAY)
    page = office.get(f"/repertoire/demandeurs/{late.requester_id}/").content.decode()
    assert late.number in page and page.count(PILL) == 2


def test_no_pill_while_the_date_is_not_past(office, bureau, technicien):
    planned = _job(bureau, technicien, start=TODAY)
    for page in (f"/interventions/{planned.number}/", "/suivi/"):
        assert PILL not in office.get(page).content.decode()
