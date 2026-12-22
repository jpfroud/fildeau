"""Demandes de correction (lot F6, spec 015, US5, FR-028, FR-029, research.md R8).

Pour un de ses jours, aujourd'hui ou passé, même dans une semaine validée ; 1 à 500
caractères ; une seule en attente par jour ; au plus cinq envoyées par jour, retirées
comprises. Retrait par la personne tant qu'elle est en attente ; réponse par la Direction
seulement (le Bureau lit, 403 en GET et en POST) ; 404 au technicien pour celle d'un autre ;
journal sans message ni réponse.
"""

import html
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.timesheets import corrections, weeks
from apps.timesheets.models import CorrectionRequest, RequestStatus

from .conftest import WEEK, at, entered

pytestmark = pytest.mark.django_db

TUESDAY = WEEK + timedelta(days=1)
MESSAGE = "Chronomètre oublié mardi soir : fin à 17 h 30."
ANSWER = "Corrigé : fin à 17 h 30."


def _page(response) -> str:
    assert response.status_code == 200, response.status_code
    return html.unescape(response.content.decode())


def _after(client, response) -> str:
    assert response.status_code == 302, response.status_code
    return _page(client.get(response.url))


def _ask(person, day=TUESDAY, message=MESSAGE):
    return corrections.create(person, day=day, message=message)


def _journal():
    return list(
        AuditEntry.objects.filter(object_type="hours_request")
        .order_by("pk")
        .values_list("action", "field", "old_value", "new_value")
    )


# Demander ------------------------------------------------------------------------------------


def test_a_person_asks_for_one_of_her_days(clock, login_client, worker, worker_b):
    client = login_client(worker)
    url = reverse("timesheets:my_request_new")
    page = _page(client.get(url, {"jour": TUESDAY.isoformat()}))
    assert f'value="{TUESDAY:%Y-%m-%d}"' in page
    assert "N'écrivez jamais de raison de santé : « absent » suffit." in page
    assert "malade" not in page  # D-564 : l'aide ne donne pas l'exemple d'une raison de santé
    response = client.post(
        url, {"day": TUESDAY.isoformat(), "message": MESSAGE, "worker": worker_b.pk}
    )
    assert response.url == f"{reverse('timesheets:mine')}?semaine={WEEK:%Y-%m-%d}"
    item = CorrectionRequest.objects.get()
    assert (item.worker, item.day, item.message, item.status) == (
        worker,
        TUESDAY,
        MESSAGE,
        RequestStatus.PENDING,
    )
    page = _page(client.get(response.url))
    assert "Demande de correction du 22.12.2026 envoyée à la Direction." in page
    assert "Mes demandes de correction" in page
    assert MESSAGE in page
    assert "En attente" in page


@pytest.mark.parametrize("message", ["", "   ", "x" * 501], ids=["vide", "espaces", "trop"])
def test_the_message_has_1_to_500_characters(clock, worker, message):
    with pytest.raises(ValidationError):
        _ask(worker, message=message)
    assert _ask(worker, message="x" * 500).message == "x" * 500


def test_today_or_a_past_day_never_before_the_entry(clock, worker):
    clock(at(TUESDAY, 18))
    with pytest.raises(ValidationError, match="aujourd'hui ou un jour passé"):
        _ask(worker, day=TUESDAY + timedelta(days=1))
    assert _ask(worker, day=TUESDAY).day == TUESDAY
    entered(worker, TUESDAY)
    with pytest.raises(ValidationError, match="avant votre entrée en fonction"):
        _ask(worker, day=WEEK)


def test_one_pending_request_per_day(clock, worker):
    first = _ask(worker)
    with pytest.raises(ValidationError, match="déjà en attente"):
        _ask(worker)
    assert _ask(worker, day=WEEK).day == WEEK
    corrections.withdraw(first.pk, actor=worker)
    assert _ask(worker).status == RequestStatus.PENDING


def test_at_most_five_requests_sent_a_day_withdrawn_ones_included(clock, worker):
    for offset in range(5):
        item = _ask(worker, day=WEEK - timedelta(days=offset))
        corrections.withdraw(item.pk, actor=worker)
    with pytest.raises(ValidationError, match="déjà envoyé 5 demandes aujourd'hui"):
        _ask(worker, day=WEEK - timedelta(days=9))
    clock(at(WEEK + timedelta(days=9)))
    assert _ask(worker, day=WEEK - timedelta(days=9))


def test_allowed_in_a_validated_week(clock, direction, worker):
    weeks.validate([worker.pk], WEEK, actor=direction)
    assert _ask(worker).status == RequestStatus.PENDING
    assert weeks.pending_requests([worker.pk], WEEK) == {worker.pk: 1}


def test_an_untracked_person_cannot_ask(clock, bureau, worker):
    with pytest.raises(ValidationError, match="pas suivies"):
        _ask(bureau)


def test_each_past_day_of_mine_links_to_a_request(clock, login_client, worker):
    page = _page(login_client(worker).get(reverse("timesheets:mine"), {"semaine": WEEK}))
    url = reverse("timesheets:my_request_new")
    assert f"{url}?jour={TUESDAY:%Y-%m-%d}" in page


# Retirer -------------------------------------------------------------------------------------


def test_the_person_withdraws_her_pending_request(clock, login_client, direction, worker):
    item = _ask(worker)
    client = login_client(worker)
    url = reverse("timesheets:my_request_withdraw", args=[item.pk])
    page = _page(client.get(reverse("timesheets:mine"), {"semaine": WEEK}))
    assert f'action="{url}"' in page
    page = _after(client, client.post(url))
    assert "Demande de correction retirée." in page
    assert "Retirée le" in page
    item.refresh_from_db()
    assert item.status == RequestStatus.WITHDRAWN
    assert item.withdrawn_at is not None
    page = _after(client, client.post(url))
    assert corrections.NOT_PENDING in page
    with pytest.raises(ValidationError, match="plus en attente"):
        corrections.answer(item.pk, actor=direction)


def test_a_technician_never_reaches_someone_elses_request(clock, login_client, worker, worker_b):
    theirs = _ask(worker_b)
    client = login_client(worker)
    url = reverse("timesheets:my_request_withdraw", args=[theirs.pk])
    assert client.post(url).status_code == 404
    page = _page(client.get(reverse("timesheets:mine"), {"semaine": WEEK}))
    assert MESSAGE not in page
    assert CorrectionRequest.objects.get(pk=theirs.pk).status == RequestStatus.PENDING


# Répondre ------------------------------------------------------------------------------------


def test_the_direction_answers_and_the_person_reads_it(clock, login_client, direction, worker):
    item = _ask(worker)
    office = login_client(direction)
    page = _page(office.get(reverse("timesheets:requests")))
    url = reverse("timesheets:request_answer", args=[item.pk])
    assert "1 demande en attente" in page
    assert f'href="{url}"' in page
    assert MESSAGE in page
    page = _page(office.get(url))
    assert "Répondre à Tom Terrain" in page
    page = _after(office, office.post(url, {"answer": ANSWER}))
    assert "Réponse envoyée à Tom Terrain." in page
    item.refresh_from_db()
    assert (item.status, item.answer, item.answered_by) == (
        RequestStatus.ANSWERED,
        ANSWER,
        direction,
    )
    page = _page(login_client(worker).get(reverse("timesheets:mine"), {"semaine": WEEK}))
    assert "Traitée" in page
    assert "Réponse de Dana Direction le" in page
    assert ANSWER in page
    # Une demande traitée ne reçoit plus de réponse : retour à la liste.
    page = _after(office, office.get(url))
    assert corrections.GONE in page


def test_an_empty_answer_still_treats_the_request(clock, direction, worker):
    item = corrections.answer(_ask(worker).pk, actor=direction, text="   ")
    assert (item.status, item.answer) == (RequestStatus.ANSWERED, "")
    with pytest.raises(ValidationError, match="500 caractères"):
        corrections.answer(_ask(worker, day=WEEK).pk, actor=direction, text="x" * 501)


def test_the_office_reads_the_requests_but_never_answers(clock, login_client, bureau, worker):
    item = _ask(worker)
    office = login_client(bureau)
    page = _page(office.get(reverse("timesheets:requests")))
    url = reverse("timesheets:request_answer", args=[item.pk])
    assert MESSAGE in page
    assert url not in page
    assert office.get(url).status_code == 403
    assert office.post(url, {"answer": ANSWER}).status_code == 403
    with pytest.raises(PermissionDenied):
        corrections.answer(item.pk, actor=bureau, text=ANSWER)
    assert CorrectionRequest.objects.get(pk=item.pk).status == RequestStatus.PENDING


def test_a_technician_is_refused_the_office_pages(clock, login_client, worker):
    item = _ask(worker)
    client = login_client(worker)
    assert client.get(reverse("timesheets:requests")).status_code == 403
    url = reverse("timesheets:request_answer", args=[item.pk])
    assert client.get(url).status_code == 403
    assert client.post(url, {"answer": ANSWER}).status_code == 403


def test_pending_first_then_answered_and_withdrawn(clock, login_client, direction, worker):
    answered = _ask(worker, day=WEEK)
    corrections.answer(answered.pk, actor=direction, text=ANSWER)
    withdrawn = _ask(worker, day=WEEK - timedelta(days=1))
    corrections.withdraw(withdrawn.pk, actor=worker)
    pending = _ask(worker, day=TUESDAY, message="Demande encore en attente")
    page = _page(login_client(direction).get(reverse("timesheets:requests")))
    assert page.index("Demande encore en attente") < page.index(ANSWER)
    assert "Retirée" in page
    assert reverse("timesheets:request_answer", args=[pending.pk]) in page
    assert reverse("timesheets:request_answer", args=[answered.pk]) not in page


def test_the_week_pages_show_the_pending_requests(clock, login_client, direction, worker):
    _ask(worker)
    office = login_client(direction)
    page = _page(office.get(reverse("timesheets:week"), {"semaine": WEEK.isoformat()}))
    assert "1 demande de correction en attente" in page
    assert reverse("timesheets:requests") in page
    page = _page(office.get(reverse("timesheets:person", args=[worker.pk]), {"semaine": WEEK}))
    assert "1 demande de correction en attente pour cette semaine." in page


# Journal -------------------------------------------------------------------------------------


def test_the_journal_keeps_the_day_and_state_never_the_message(clock, direction, worker):
    first = _ask(worker)
    corrections.withdraw(first.pk, actor=worker)
    second = _ask(worker)
    corrections.answer(second.pk, actor=direction, text=ANSWER)
    rows = _journal()
    assert [row[0] for row in rows] == [
        "hours_request.add",
        "hours_request.withdraw",
        "hours_request.add",
        "hours_request.answer",
    ]
    assert rows[1][2:] == ("22.12.2026 · En attente", "22.12.2026 · Retirée")
    assert rows[3][2:] == ("22.12.2026 · En attente", "22.12.2026 · Traitée")
    assert {row[1] for row in rows} == {"Tom Terrain"}
    text = repr(rows)
    assert MESSAGE not in text
    assert ANSWER not in text
