"""Commandes des notifications (spec 004, T024, T025 ; contracts/routes.md) : création des clés
(jamais affichées ailleurs que sur la sortie lue par ``fildeau push-setup``) et passe de la
minute (une ligne ``RESULT``, des nombres seulement).
"""

from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.notifications import push, urgent, webpush
from apps.notifications.models import Device, Kind, Notification, UrgentDispatch
from tests import factories
from tests.notifications.conftest import FakePushService
from tests.notifications.test_services import POINT, SIXTEEN


def _run(*args) -> str:
    out = StringIO()
    call_command(*args, stdout=out)
    return out.getvalue()


# push_keys ------------------------------------------------------------------------------------


def test_push_keys_writes_one_new_valid_pair_and_nothing_else():
    # Sans accès à la base dans ce test : une seule requête le ferait échouer.
    output = _run("push_keys")
    lines = output.strip().splitlines()
    assert [line.split("=", 1)[0] for line in lines] == [
        "FILDEAU_PUSH_PUBLIC_KEY",
        "FILDEAU_PUSH_PRIVATE_KEY",
    ]
    public, private = (line.split("=", 1)[1] for line in lines)
    assert webpush.pair_is_valid(public, private)
    assert _run("push_keys") != output


@pytest.mark.parametrize(
    ("public", "private", "state", "code"),
    [
        ("", "", "missing", 1),
        ("pas-une-clé", "pas-une-clé", "invalid", 1),
    ],
)
def test_push_keys_check_without_a_valid_pair(settings, public, private, state, code):
    settings.FILDEAU_PUSH_PUBLIC_KEY = public
    settings.FILDEAU_PUSH_PRIVATE_KEY = private
    out = StringIO()
    with pytest.raises(SystemExit) as stopped:
        call_command("push_keys", "--check", stdout=out)
    assert stopped.value.code == code
    assert out.getvalue().strip() == f"RESULT push keys {state}"


def test_push_keys_check_never_shows_the_pair(settings):
    public, private = webpush.new_pair()
    other_public, _ = webpush.new_pair()
    settings.FILDEAU_PUSH_PUBLIC_KEY = other_public
    settings.FILDEAU_PUSH_PRIVATE_KEY = private
    with pytest.raises(SystemExit):
        call_command("push_keys", "--check", stdout=StringIO())
    settings.FILDEAU_PUSH_PUBLIC_KEY = public
    output = _run("push_keys", "--check")
    assert output.strip() == "RESULT push keys ok"
    assert private not in output
    assert public not in output


# notifications_tick ----------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_the_minute_pass_alerts_the_office_and_sends_to_its_devices(
    push_keys, bureau, direction, technicien, open_request
):
    Device.objects.create(
        user=bureau,
        endpoint="https://fcm.googleapis.com/fcm/send/bureau-fictif",
        p256dh=POINT,
        auth=SIXTEEN,
        name="Firefox sur Windows",
    )
    open_request.refresh_from_db()
    dispatch = urgent.send_designated(
        open_request,
        worker=technicien,
        start=timezone.localtime().time(),
        duration=60,
        message="",
        version=open_request.version,
        actor=bureau,
    ).dispatch
    UrgentDispatch.objects.filter(pk=dispatch.pk).update(
        alert_due_at=timezone.now() - timedelta(minutes=1)
    )
    service = FakePushService()
    with push.use_transport(service):
        first = _run("notifications_tick")
        again = _run("notifications_tick")
    assert first.strip() == "RESULT notifications alerts=1 pushed=1 failed=0"
    assert again.strip() == "RESULT notifications alerts=0 pushed=0 failed=0"
    assert [call["url"] for call in service.calls] == [
        "https://fcm.googleapis.com/fcm/send/bureau-fictif"
    ]
    assert Notification.objects.filter(kind=Kind.URGENT_UNANSWERED).count() == 2
    assert open_request.number not in first


@pytest.mark.django_db
def test_the_minute_pass_closes_dispatches_of_finished_interventions(
    bureau, technicien, open_request
):
    open_request.refresh_from_db()
    dispatch = urgent.send_designated(
        open_request,
        worker=technicien,
        start=timezone.localtime().time(),
        duration=60,
        message="",
        version=open_request.version,
        actor=bureau,
    ).dispatch
    factories.force_status(open_request, "terminee")
    UrgentDispatch.objects.filter(pk=dispatch.pk).update(
        alert_due_at=timezone.now() - timedelta(minutes=1)
    )
    assert _run("notifications_tick").strip() == ("RESULT notifications alerts=0 pushed=0 failed=0")
    dispatch.refresh_from_db()
    assert dispatch.state == "closed"
