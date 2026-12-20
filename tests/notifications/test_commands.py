"""Commandes des notifications (spec 004, T024, T025 ; contracts/routes.md) : création des clés
(jamais affichées ailleurs que sur la sortie lue par ``fildeau push-setup``) et passe de la
minute (une ligne ``RESULT``, des nombres seulement).
"""

from datetime import UTC, date, datetime, timedelta
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.db import transaction
from django.utils import timezone

from apps.notifications import push, urgent, webpush, worksites
from apps.notifications.models import Device, Kind, Notification, UrgentDispatch
from tests import factories
from tests.notifications.conftest import FakePushService
from tests.notifications.test_services import POINT, SIXTEEN
from tests.worksites import make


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
    # La ligne des urgences ne change pas ; celle des retards la suit (D-223).
    assert first.strip().splitlines() == [
        "RESULT notifications alerts=1 pushed=1 failed=0",
        "RESULT worksites late=0 pushed=0 failed=0",
        "RESULT fleet deadlines=0 pushed=0 failed=0",
    ]
    assert again.strip().splitlines()[0] == "RESULT notifications alerts=0 pushed=0 failed=0"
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
    lines = _run("notifications_tick").strip().splitlines()
    assert lines[0] == "RESULT notifications alerts=0 pushed=0 failed=0"
    dispatch.refresh_from_db()
    assert dispatch.state == "closed"


# Retards des chantiers dans la passe de la minute (lot F5, D-223, D-273) ---------------------

MONDAY_NINE = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)  # lundi 14.12.2026, 9 h en Suisse


@pytest.fixture
def late_site(bureau):
    with transaction.atomic():  # tests transactionnels : les verrous des services
        site = make.worksite(bureau)
        make.step(site, bureau, label="Dépose", start=date(2026, 12, 9), end=date(2026, 12, 11))
    return site


@pytest.mark.django_db(transaction=True)
def test_the_minute_pass_tells_the_direction_of_a_late_step_once(
    push_keys, monkeypatch, direction, late_site
):
    monkeypatch.setattr(timezone, "now", lambda: MONDAY_NINE)
    Device.objects.create(
        user=direction,
        endpoint="https://fcm.googleapis.com/fcm/send/direction-fictif",
        p256dh=POINT,
        auth=SIXTEEN,
        name="Firefox sur Windows",
    )
    service = FakePushService()
    with push.use_transport(service):
        first = _run("notifications_tick")
        again = _run("notifications_tick")
    assert first.strip().splitlines() == [
        "RESULT notifications alerts=0 pushed=0 failed=0",
        "RESULT worksites late=1 pushed=1 failed=0",
        "RESULT fleet deadlines=0 pushed=0 failed=0",
    ]
    assert again.strip().splitlines()[1] == "RESULT worksites late=0 pushed=0 failed=0"
    assert late_site.number not in first
    [note] = Notification.objects.filter(kind=Kind.WORKSITE_LATE)
    assert note.recipient == direction and note.worksite == late_site
    assert len(service.calls) == 1


@pytest.mark.django_db(transaction=True)
def test_a_failed_late_delivery_exits_with_code_3(
    push_keys, monkeypatch, direction, late_site, caplog
):
    # L'envoi des retards en panne (base, par exemple) : code 3, la ligne des urgences écrite,
    # jamais le nom du chantier au journal (D-273).
    monkeypatch.setattr(timezone, "now", lambda: MONDAY_NINE)

    def broken(ids):
        raise RuntimeError(f"base indisponible pour {late_site.name}")

    monkeypatch.setattr(push, "deliver", broken)
    out = StringIO()
    with pytest.raises(CommandError) as caught:
        call_command("notifications_tick", stdout=out)
    assert caught.value.returncode == 3
    assert out.getvalue().strip().splitlines() == [
        "RESULT notifications alerts=0 pushed=0 failed=0"
    ]
    assert "contrôle des retards des chantiers en échec (RuntimeError)" in caplog.text
    assert late_site.name not in caplog.text


@pytest.mark.django_db(transaction=True)
def test_a_failed_late_check_delivers_the_urgents_then_exits_with_code_3(
    push_keys, monkeypatch, bureau, technicien, open_request, late_site, caplog
):
    """D-273 : urgences livrées et leur ligne écrite, puis code 3 ; rien de marqué."""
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

    def broken(now=None):
        raise RuntimeError(f"base indisponible pour {late_site.name}")

    monkeypatch.setattr(worksites, "notify_late_steps", broken)
    out = StringIO()
    service = FakePushService()
    with push.use_transport(service), pytest.raises(CommandError) as caught:
        call_command("notifications_tick", stdout=out)
    assert caught.value.returncode == 3
    assert out.getvalue().strip().splitlines() == [
        "RESULT notifications alerts=1 pushed=1 failed=0"
    ]
    assert len(service.calls) == 1
    assert "contrôle des retards des chantiers en échec (RuntimeError)" in caplog.text
    assert late_site.name not in caplog.text
    late_site.steps.get().refresh_from_db()
    assert late_site.steps.get().late_notice_end is None
