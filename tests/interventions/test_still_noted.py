"""Un nouveau locataire au bon, l'ancienne au répertoire (constats R09-1 et R09-3, D-782).

La demande partait au nom de « M. Nouveau Modèle », la fiche du logement disait toujours « Mme
Ancienne Modèle », et rien ne signalait la contradiction : la demande suivante et les entretiens
repartaient avec l'ancienne. La fiche de l'intervention le demande maintenant au bureau, et ne
change rien sans sa réponse. Données fictives, horloge figée.
"""

import re
from datetime import UTC, date, datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.core.models import AuditEntry
from apps.directory import services
from apps.directory.models import Occupancy
from apps.interventions import occupants
from apps.interventions.models import ContactRole, Intervention, Status
from tests import factories

pytestmark = pytest.mark.django_db

TODAY = date(2026, 12, 22)
QUESTION = "Le répertoire note encore"


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 22, 9, 0, tzinfo=UTC))


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def home(bureau):
    """Logement 31 : le répertoire y note Mme Ancienne Modèle depuis le 10.01.2024."""
    home = factories.location(designation="31", floor="3")
    home.noted = factories.person("Mme Ancienne Modèle", phone="078 000 91 01")
    services.record_occupant(
        location=home, person=home.noted, start_date=date(2024, 1, 10), actor=bureau
    )
    return home


@pytest.fixture
def newcomer():
    return factories.person("M. Nouveau Modèle", phone="078 000 91 02")


def _job(actor, home, contact, role=ContactRole.OCCUPANT) -> Intervention:
    return factories.intervention(
        actor, location_=home, onsite_contact=contact, onsite_contact_role=role
    )


def _url(job, name="occupant") -> str:
    return reverse(f"interventions:{name}", args=[job.number])


def _sheet(client, job) -> str:
    return client.get(_url(job, "detail")).content.decode()


def _answer(client, job, answer, page=None, **data):
    seen = re.search(r'name="vu" value="([^"]+)"', page or _sheet(client, job)).group(1)
    return client.post(_url(job), {"vu": seen, "reponse": answer, **data})


def _rows(home) -> list[tuple]:
    rows = home.occupancies.order_by("start_date", "pk")
    return list(rows.values_list("person__name", "start_date", "end_date"))


UNTOUCHED = [("Mme Ancienne Modèle", date(2024, 1, 10), None)]


def test_the_sheet_asks_and_changes_nothing_by_itself(office, bureau, home, newcomer):
    job = _job(bureau, home, newcomer)
    page = _sheet(office, job)
    block = page[page.index('aria-label="Occupant du logement"') :]
    block = block[: block.index("</section>")]
    assert QUESTION in block and "Mme Ancienne Modèle" in block
    assert reverse("directory:location", args=[home.pk]) in block
    assert "M. Nouveau Modèle y habite maintenant</button>" in block
    assert "Laisser</button>" in block
    assert 'type="date" name="start_date" value="2026-12-22"' in block  # le jour de la demande
    assert _rows(home) == UNTOUCHED


def test_the_newcomer_lives_there_and_the_former_keeps_a_line(office, bureau, home, newcomer):
    job = _job(bureau, home, newcomer)
    response = _answer(office, job, "habite", start_date="2026-12-01")
    assert response.status_code == 302 and response.url == _url(job, "detail")
    assert _rows(home) == [
        ("Mme Ancienne Modèle", date(2024, 1, 10), date(2026, 12, 1)),
        ("M. Nouveau Modèle", date(2026, 12, 1), None),
    ]
    page = _sheet(office, job)
    assert "Occupant enregistré : M. Nouveau Modèle, depuis le 01.12.2026." in page
    assert QUESTION not in page
    written = AuditEntry.objects.filter(object_type="occupancy", actor=bureau)
    assert {"occupancy.end", "occupancy.start"} <= set(written.values_list("action", flat=True))


def test_leaving_it_is_remembered_for_this_contact_only(office, bureau, home, newcomer):
    """La mère répond au téléphone, le fils habite là : on ne le redemande pas chaque fois."""
    job = _job(bureau, home, newcomer)
    assert _answer(office, job, "laisser").url == _url(job, "detail")
    assert _rows(home) == UNTOUCHED
    page = _sheet(office, job)
    assert QUESTION not in page
    assert "Le répertoire garde Mme Ancienne Modèle dans ce logement." in page
    assert QUESTION not in _sheet(office, _job(bureau, home, newcomer))
    other = factories.person("Mme Tierce Modèle")
    assert QUESTION in _sheet(office, _job(bureau, home, other))
    entry = AuditEntry.objects.get(action=occupants.KEPT)
    assert (entry.actor, entry.new_value) == (bureau, job.number)


def test_an_entry_before_the_noted_occupant_is_refused_on_the_sheet(office, bureau, home, newcomer):
    job = _job(bureau, home, newcomer)
    response = _answer(office, job, "habite", start_date="2023-01-01")
    page = response.content.decode()
    assert response.status_code == 200 and QUESTION in page
    assert "Mme Ancienne Modèle habite là depuis le 10.01.2024." in page
    noted = reverse("directory:occupancy_update", args=[home.occupancies.get().pk])
    assert f'<a href="{noted}">Corriger ses dates</a>' in page
    assert 'value="2023-01-01"' in page  # la saisie reste
    assert "Indiquez la date d" in _answer(office, job, "habite").content.decode()
    assert _rows(home) == UNTOUCHED


def test_an_answer_to_another_question_records_nothing(office, bureau, home, newcomer):
    """La page est ouverte ; quelqu'un change le contact, puis on répond."""
    job = _job(bureau, home, newcomer)
    page = _sheet(office, job)
    Intervention.objects.filter(pk=job.pk).update(
        onsite_contact=factories.person("Mme Tierce Modèle")
    )
    for answer in ("habite", "laisser"):
        _answer(office, job, answer, page=page, start_date="2026-12-22")
    assert escape(occupants.CHANGED) in _sheet(office, job)
    assert _rows(home) == UNTOUCHED
    assert not AuditEntry.objects.filter(action=occupants.KEPT).exists()


def test_a_second_tap_records_nothing_more(office, bureau, home, newcomer):
    job = _job(bureau, home, newcomer)
    page = _sheet(office, job)
    for _ in range(2):
        assert _answer(office, job, "habite", page=page, start_date="2026-12-22").status_code == 302
    assert len(_rows(home)) == 2


@pytest.mark.parametrize("role", [ContactRole.CONCIERGE, ContactRole.AUTRE])
def test_only_an_occupant_contradicts_the_directory(office, bureau, home, newcomer, role):
    assert QUESTION not in _sheet(office, _job(bureau, home, newcomer, role))


def test_the_same_name_in_two_records_is_not_a_newcomer(office, bureau, home):
    twin = factories.person("Mme Ancienne Modèle", phone="079 111 22 33")
    assert QUESTION not in _sheet(office, _job(bureau, home, twin))


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (date(2020, 1, 1), date(2024, 1, 10)),  # a déménagé avant Mme Ancienne
        (date(2027, 3, 1), None),  # annoncé pour mars (D-777)
    ],
)
def test_a_contact_who_left_or_is_announced_is_already_known(
    office, bureau, home, newcomer, start, end
):
    if end is None:
        home.occupancies.update(end_date=start)
    Occupancy.objects.create(person=newcomer, location=home, start_date=start, end_date=end)
    assert QUESTION not in _sheet(office, _job(bureau, home, newcomer))


def test_a_request_older_than_the_noted_occupant_says_nothing(office, bureau, home, newcomer):
    job = _job(bureau, home, newcomer)
    Intervention.objects.filter(pk=job.pk).update(
        created_at=timezone.now() - timedelta(days=365 * 4)
    )
    assert QUESTION not in _sheet(office, job)


def test_a_finished_job_asks_nothing(office, bureau, home, newcomer):
    job = _job(bureau, home, newcomer)
    Intervention.objects.filter(pk=job.pk).update(status=Status.TERMINEE)
    assert QUESTION not in _sheet(office, job)


def test_an_empty_home_or_a_common_part_asks_nothing(office, bureau, home, newcomer):
    home.occupancies.update(end_date=TODAY)
    assert QUESTION not in _sheet(office, _job(bureau, home, newcomer))
    cellar = factories.location(home.building, kind="partie_commune", floor="", designation="Cave")
    assert QUESTION not in _sheet(office, _job(bureau, cellar, newcomer))


def test_only_the_office_answers(login_client, bureau, technicien, home, newcomer):
    job = _job(bureau, home, newcomer)
    seen = f"{newcomer.pk}-{home.occupancies.get().pk}"
    client = login_client(technicien)
    for answer in ("habite", "laisser"):
        data = {"vu": seen, "reponse": answer, "start_date": "2026-12-22"}
        assert client.post(_url(job), data).status_code == 403
    assert _rows(home) == UNTOUCHED
    assert not AuditEntry.objects.filter(action=occupants.KEPT).exists()
    assert login_client(bureau).get(_url(job)).status_code == 405
