"""« Envoyer en urgence » : la journée de chacun à côté de son nom (N-G1, D-484 ; spécification
004, FR-015).

Avant d'envoyer : ses rendez-vous du jour (« 10:00–11:30, Rue … »), « Congé » ou « Absent » sans
jamais le motif, « Rien de planifié » quand il n'y a rien, jamais « Disponible » deviné ; « Ne
reçoit pas les notifications » sans appareil ; son numéro pour l'appeler. Rien n'empêche de le
choisir. Données fictives seulement.
"""

import re
from datetime import UTC, datetime, time

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from apps.interventions import workday
from apps.interventions.models import Absence
from apps.notifications.models import Device
from apps.staff.models import Employee
from tests import factories

pytestmark = pytest.mark.django_db

MOMENT = datetime(2027, 1, 12, 6, 0, tzinfo=UTC)  # un mardi, 07:00 en Suisse


@pytest.fixture(autouse=True)
def _fixed_clock(monkeypatch):
    """Un mardi matin fixe, jamais la date du jour : un week-end ou un soir ne change rien aux
    essais (règle du projet ; relecture de f4 n° 10)."""
    monkeypatch.setattr(timezone, "now", lambda: MOMENT)


def _absence(worker, actor, *, period="journee", reason="conge"):
    today = timezone.localdate()
    return Absence.objects.create(
        worker=worker,
        start_date=today,
        end_date=today,
        period=period,
        reason=reason,
        created_by=actor,
    )


def _page(login_client, bureau, open_request) -> str:
    url = reverse("notifications:dispatch", args=[open_request.number])
    return login_client(bureau).get(url).content.decode()


def _row(page: str, worker) -> str:
    """La rangée d'une personne, de son bouton radio à la fin de son étiquette."""
    start = page.index(f'value="{worker.pk}" id="id_worker_')
    return page[start : page.index("</label>", start)]


def _days(page: str, *workers) -> dict:
    """Les lignes de la journée de chaque personne, par compte."""
    return {
        worker.pk: re.findall(r'<span class="urg-day-line">(.*?)</span>', _row(page, worker))
        for worker in workers
    }


def test_each_row_tells_the_day_without_the_reason(
    login_client, bureau, technicien, technicien_b, make_user, open_request
):
    today = timezone.localdate()
    job = factories.planned(
        bureau, [technicien], today, "heure", start_time=time(10, 0), end_time=time(11, 30)
    )
    early = factories.planned(bureau, [technicien], today, "matin")
    _absence(technicien_b, bureau, period="matin", reason="formation")
    free = make_user("technicien.libre", role="technicien", first_name="Léa", last_name="Libre")
    page = _page(login_client, bureau, open_request)
    days = _days(page, technicien, technicien_b, free)
    street = escape(job.location.building.street_line)
    early_street = escape(early.location.building.street_line)
    # Dans l'ordre de l'heure : le matin (dès l'ouverture) avant 10:00.
    assert days[technicien.pk] == [f"Matin, {early_street}", f"10:00–11:30, {street}"]
    assert days[technicien_b.pk] == ["Absent le matin"]
    assert days[free.pk] == ["Rien de planifié"]
    assert "ormation" not in _row(page, technicien_b)
    assert "Disponible" not in "".join(_row(page, worker) for worker in (technicien, free))
    # Rien n'empêche de choisir une personne absente ou occupée (D-032).
    for worker in (technicien, technicien_b):
        assert "disabled" not in _row(page, worker)


def test_a_leave_says_conge_and_never_more(login_client, bureau, technicien, open_request):
    _absence(technicien, bureau, period="apres_midi", reason="conge")
    days = _days(_page(login_client, bureau, open_request), technicien)
    assert days[technicien.pk] == [escape("Congé l'après-midi")]


def test_without_a_device_the_row_says_so(
    login_client, bureau, technicien, technicien_b, open_request
):
    Device.objects.create(
        user=technicien_b,
        endpoint="https://fcm.googleapis.com/fcm/send/appareil-fictif-jour",
        p256dh="BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
        auth="valeur-fictive",
        name="Chrome sur Android",
    )
    page = _page(login_client, bureau, open_request)
    mine = re.search(rf'value="{technicien.pk}" id="(id_worker_\d+)"', page).group(1)
    theirs = re.search(rf'value="{technicien_b.pk}" id="(id_worker_\d+)"', page).group(1)
    assert (
        f'<span class="urg-nopush" id="{mine}_notif">Ne reçoit pas les notifications</span>' in page
    )
    assert f'{mine}_journee {mine}_notif {mine}_etat"' in page
    assert f'id="{theirs}_notif"' not in page
    assert f'aria-describedby="{theirs}_fonction {theirs}_journee {theirs}_etat"' in page


def test_the_row_offers_to_call_the_work_phone(login_client, bureau, technicien, open_request):
    Employee.objects.update_or_create(
        user=technicien, defaults={"work_phone": "+41 (0)79 123 45 67"}
    )
    page = _page(login_client, bureau, open_request)
    assert (
        '<a class="tel i-phone" href="tel:+41791234567"><span class="visually-hidden">'
        "Appeler Tom Terrain au </span>+41 (0)79 123 45 67</a>"
    ) in page


def test_the_day_texts_read_a_fixed_number_of_times(
    bureau, technicien, technicien_b, make_user, django_assert_max_num_queries
):
    today = timezone.localdate()
    factories.planned(bureau, [technicien, technicien_b], today, "journee")
    people = [technicien, technicien_b]
    with django_assert_max_num_queries(8) as captured:
        workday.day_texts(people, today)
    few = len(captured)
    people += [make_user(f"renfort.{n}", role="technicien") for n in range(3)]
    with django_assert_max_num_queries(few):
        texts = workday.day_texts(people, today)
    assert texts[people[-1].pk] == ["Rien de planifié"]
