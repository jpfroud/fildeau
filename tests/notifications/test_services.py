"""Création et lecture des notifications, appareils (spec 004, T006 ; FR-001 à FR-009, FR-013).

Comptes et données fictifs ; aucun envoi aux appareils (pas de clés en test).
"""

from datetime import timedelta
from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.notifications import services, webpush
from apps.notifications.models import (
    MAX_DEVICES,
    MAX_TEXT,
    Device,
    Kind,
    Mode,
    Notification,
    State,
    UrgentDispatch,
)
from tests import factories

pytestmark = pytest.mark.django_db

ENDPOINT = "https://fcm.googleapis.com/fcm/send/appareil-{}"
# Point de la courbe P-256 et valeur de 16 octets (RFC 8291, annexe A) : un abonnement valide.
POINT = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
SIXTEEN = "BTBZMqHH6r4Tts7J_aSIgg"
ANDROID = (
    "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Mobile Safari/537.36"
)


def _note(user, kind=Kind.ASSIGNED, **extra):
    return Notification.objects.create(recipient=user, kind=kind, text="Texte d'essai", **extra)


def _subscribe(user, number=1, *, agent=ANDROID):
    return services.subscribe(
        user, endpoint=ENDPOINT.format(number), p256dh=POINT, auth=SIXTEEN, user_agent=agent
    )


# Création (FR-001, FR-009) ----------------------------------------------------------------------


def test_one_notification_per_recipient_never_for_the_author(
    bureau, technicien, technicien_b, open_request
):
    created = services.notify(
        [technicien, technicien_b, bureau],
        Kind.ASSIGNED,
        actor=bureau,
        intervention=open_request,
        facts=" : lundi matin",
    )
    assert sorted(note.recipient_id for note in created) == [technicien.pk, technicien_b.pk]
    text = f"Nouvelle intervention n° {open_request.number} : lundi matin"
    assert {note.text for note in created} == {text}
    assert not Notification.objects.filter(recipient=bureau).exists()


def test_inactive_accounts_get_nothing(bureau, technicien, technicien_b, open_request):
    get_user_model().objects.filter(pk=technicien_b.pk).update(is_active=False)
    created = services.notify(
        [technicien.pk, technicien_b.pk], Kind.CANCELLED, actor=bureau, intervention=open_request
    )
    assert [note.recipient_id for note in created] == [technicien.pk]


def test_nobody_left_creates_nothing(bureau, open_request):
    assert services.notify([bureau], Kind.ASSIGNED, actor=bureau, intervention=open_request) == []
    assert not Notification.objects.exists()


def test_a_notification_from_fildeau_itself_has_no_author(bureau, direction, open_request):
    created = services.notify(
        services.office_accounts(), Kind.URGENT_UNANSWERED, actor=None, intervention=open_request
    )
    assert {note.recipient_id for note in created} == {bureau.pk, direction.pk}


def test_text_is_cut_to_the_column(bureau, technicien, open_request):
    note = services.notify(
        [technicien], Kind.ASSIGNED, actor=bureau, intervention=open_request, facts="x" * 500
    )[0]
    assert len(note.text) == MAX_TEXT


# Pastille et liste (FR-002, FR-003) ---------------------------------------------------------------


def test_unread_and_read_all_count_only_ones_own(technicien, technicien_b):
    for _ in range(3):
        _note(technicien)
    _note(technicien, read_at=timezone.now())
    _note(technicien_b)
    assert services.unread_count(technicien) == 3
    assert services.mark_all_read(technicien) == 3
    assert services.unread_count(technicien) == 0
    assert services.unread_count(technicien_b) == 1


def test_list_is_newest_first(technicien):
    old = _note(technicien, created_at=timezone.now() - timedelta(days=2))
    new = _note(technicien)
    assert list(services.page_of(technicien, 1).object_list) == [new, old]


# Liens et détails selon les droits du moment (FR-003, FR-013) -------------------------------------


def _row(user, note):
    return services.rows(user, [note])[0]


def test_the_office_opens_its_page_with_title_and_address(bureau, direction, open_request):
    note = _note(bureau, intervention=open_request)
    row = _row(bureau, note)
    assert row.url == reverse("interventions:detail", args=[open_request.number])
    assert row.title == "Fuite sous l'évier"
    assert row.place == open_request.location.building.street_line
    assert row.place.startswith("Rue des Essais")


def test_a_technician_opens_his_page_while_he_is_on_it(bureau, technicien, technicien_b):
    job = factories.planned(bureau, [technicien], timezone.localdate() + timedelta(days=3))
    assigned = Notification.objects.get(recipient=technicien, kind=Kind.ASSIGNED)
    assert _row(technicien, assigned).url == reverse("field:detail", args=[job.number])
    assert _row(technicien, assigned).place == job.location.building.street_line
    factories.planned(
        bureau, [technicien_b], timezone.localdate() + timedelta(days=3), intervention_=job
    )
    removed = Notification.objects.get(recipient=technicien, kind=Kind.REMOVED)
    street = job.location.building.street_line
    for note in (assigned, removed):
        row = _row(technicien, note)
        # D-625 (constat R27-3) : plus de lien, mais ce qu'il savait à l'envoi, objet et rue.
        assert (row.url, row.title, row.place) == ("", job.title, street)
        assert row.notification.text


def test_an_offer_opens_its_card_for_those_who_received_it(bureau, technicien, open_request):
    dispatch = UrgentDispatch.objects.create(
        intervention=open_request,
        mode=Mode.TEAM,
        state=State.PROPOSED,
        sent_by=bureau,
        alert_delay=10,
        alert_due_at=timezone.now() + timedelta(minutes=10),
    )
    dispatch.recipients.set([technicien])
    note = _note(technicien, Kind.URGENT_OFFER, intervention=open_request, dispatch=dispatch)
    row = _row(technicien, note)
    assert row.url == reverse("notifications:card", args=[dispatch.pk])
    assert row.title == "Fuite sous l'évier"
    UrgentDispatch.objects.filter(pk=dispatch.pk).update(state=State.WITHDRAWN)
    row = _row(technicien, note)
    assert row.url == reverse("notifications:card", args=[dispatch.pk])  # « plus proposée »
    assert (row.title, row.place) == ("", "")


def test_office_kinds_never_open_the_technician_page(bureau, technicien):
    job = factories.planned(bureau, [technicien], timezone.localdate() + timedelta(days=1))
    note = _note(technicien, Kind.URGENT_TAKEN, intervention=job)
    assert _row(technicien, note).url == ""
    assert _row(bureau, _note(bureau, Kind.URGENT_TAKEN, intervention=job)).url == reverse(
        "interventions:detail", args=[job.number]
    )


def test_leave_links_follow_the_role(direction, bureau, technicien):
    assert _row(direction, _note(direction, Kind.LEAVE_REQUEST)).url == reverse("staff:leave")
    assert _row(bureau, _note(bureau, Kind.LEAVE_REQUEST)).url == ""
    assert _row(technicien, _note(technicien, Kind.LEAVE_DECISION)).url == reverse("staff:my_leave")


def test_opening_marks_read_and_another_ones_is_not_found(bureau, technicien, open_request):
    note = _note(bureau, intervention=open_request)
    found, url = services.open_notification(bureau, note.pk)
    assert found.read_at is not None
    assert url == reverse("interventions:detail", args=[open_request.number])
    first_read = found.read_at
    assert services.open_notification(bureau, note.pk)[0].read_at == first_read
    with pytest.raises(Notification.DoesNotExist):
        services.open_notification(technicien, note.pk)


# Effacement (FR-007, FR-008) ----------------------------------------------------------------------


def test_purge_keeps_ninety_days_and_removes_devices_of_disabled_accounts(technicien, technicien_b):
    now = timezone.now()
    old = _note(technicien, created_at=now - timedelta(days=90, minutes=1))
    kept = _note(technicien, created_at=now - timedelta(days=89, hours=23))
    _subscribe(technicien, 1)
    gone = _subscribe(technicien_b, 2)
    get_user_model().objects.filter(pk=technicien_b.pk).update(is_active=False)
    assert services.purge(now) == "Notifications effacées : 1 ; appareils retirés : 1."
    assert list(Notification.objects.all()) == [kept]
    assert not Notification.objects.filter(pk=old.pk).exists()
    assert not Device.objects.filter(pk=gone.pk).exists()
    assert services.purge(now) == ""


def test_the_night_purge_runs_the_hook(technicien):
    _note(technicien, created_at=timezone.now() - timedelta(days=120))
    out = StringIO()
    call_command("purge_expired", stdout=out)
    assert "Notifications effacées : 1 ; appareils retirés : 0." in out.getvalue()
    assert not Notification.objects.exists()


# Appareils (FR-004, FR-005, D-218) ----------------------------------------------------------------


def test_subscribe_names_the_device_and_takes_over_the_same_browser(technicien, technicien_b):
    device = _subscribe(technicien)
    assert device.name == "Chrome sur Android"
    assert device.user == technicien
    Device.objects.filter(pk=device.pk).update(last_failure_at=timezone.now())
    again = _subscribe(technicien_b)
    assert again.pk == device.pk
    assert again.user == technicien_b
    assert again.last_failure_at is None
    assert Device.objects.count() == 1


@pytest.mark.parametrize(
    ("endpoint", "p256dh", "auth"),
    [
        ("https://192.0.2.10/push", POINT, SIXTEEN),
        (ENDPOINT.format(1), SIXTEEN, SIXTEEN),
        (ENDPOINT.format(1), POINT, POINT),
        (ENDPOINT.format(1), "B" + "A" * 86, SIXTEEN),
    ],
)
def test_bad_subscriptions_are_refused(technicien, endpoint, p256dh, auth):
    with pytest.raises(services.RefusedSubscription):
        services.subscribe(technicien, endpoint=endpoint, p256dh=p256dh, auth=auth, user_agent="")
    assert not Device.objects.exists()


def test_ten_devices_at_most_the_oldest_leaves(technicien):
    first = _subscribe(technicien, 0)
    for number in range(1, MAX_DEVICES + 1):
        _subscribe(technicien, number)
    assert Device.objects.filter(user=technicien).count() == MAX_DEVICES
    assert not Device.objects.filter(pk=first.pk).exists()


@pytest.mark.parametrize(
    ("agent", "name"),
    [
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
            "Safari sur iPhone",
        ),
        (ANDROID, "Chrome sur Android"),
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
            "Edge sur Windows",
        ),
        (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.5; rv:133.0) Gecko/20100101 Firefox/133.0",
            "Firefox sur Mac",
        ),
        (
            "Mozilla/5.0 (Linux; Android 14; SM-S921B) AppleWebKit/537.36 (KHTML, like Gecko) "
            "SamsungBrowser/27.0 Chrome/125.0.0.0 Mobile Safari/537.36",
            "Samsung Internet sur Android",
        ),
        ("", "Navigateur"),
        ("curl/8.0", "Navigateur"),
    ],
)
def test_device_names_are_short_and_readable(agent, name):
    assert services.device_name(agent) == name


def test_point_is_a_valid_subscription():
    assert webpush.check_subscription(POINT, SIXTEEN)
