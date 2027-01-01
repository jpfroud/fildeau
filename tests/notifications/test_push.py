"""Envoi aux appareils (spec 004, T005 ; revue technique R12 ; SC-004).

Faux service de notification (``push.use_transport``) : aucun réseau. Les clés du serveur sont
créées pour chaque test (fixture ``push_keys``) ; sans elles, rien ne part.
"""

import json
import logging
import os
import subprocess  # nosec B404 : interpréteur de l'essai, texte fixe
import sys
import threading
import time

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from django.db import transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.notifications import push, services, webpush
from apps.notifications.models import KINDS, Device, Kind, Notification
from tests.notifications import crypto
from tests.notifications.conftest import FakePushService

pytestmark = pytest.mark.django_db

ENDPOINT = "https://fcm.googleapis.com/fcm/send/appareil-{}"


class Phone:
    """Un appareil abonné, avec ce qu'il faut pour lire ce qu'il reçoit."""

    def __init__(self, user, number=1):
        self.receiver = ec.generate_private_key(ec.SECP256R1())
        self.shared = os.urandom(16)
        self.device = Device.objects.create(
            user=user,
            endpoint=ENDPOINT.format(number),
            p256dh=webpush.b64encode(crypto.point(self.receiver)),
            auth=webpush.b64encode(self.shared),
            name="Chrome sur Android",
            activated_at=timezone.now(),
        )

    def read(self, call) -> dict:
        return json.loads(crypto.decrypt(call["body"], self.receiver, self.shared))


FACTS = " : mardi matin, rue des Essais"


def _created(worker, intervention, actor, kind=Kind.ASSIGNED):
    return services.notify([worker], kind, actor=actor, intervention=intervention, facts=FACTS)


def _assigned(worker, intervention, actor, kind=Kind.ASSIGNED):
    """Notification créée puis validée : l'envoi programmé après la validation part."""
    with TestCase.captureOnCommitCallbacks(execute=True):
        return _created(worker, intervention, actor, kind)


# Texte envoyé (FR-006, SC-004) ---------------------------------------------------------------


@pytest.mark.parametrize("kind", list(KINDS))
def test_device_text_is_the_kind_and_the_number_only(kind):
    text = push.push_text(kind, "2026-0042")
    assert "{" not in text
    assert ":" not in text
    if "{number}" in KINDS[kind].device:
        assert text.endswith("n° 2026-0042")


def test_what_the_phone_reads_is_the_kind_the_number_and_a_link(
    push_service, technicien, bureau, open_request
):
    phone = Phone(technicien)
    note = _assigned(technicien, open_request, bureau)[0]
    assert len(push_service.calls) == 1
    assert phone.read(push_service.calls[0]) == {
        "body": f"Nouvelle intervention n° {open_request.number}",
        "url": reverse("notifications:open", args=[note.pk]),
        "tag": f"fildeau-{note.pk}",
    }
    # Le texte de la cloche garde les précisions ; l'appareil ne les reçoit pas.
    assert "rue des Essais" in note.text
    assert b"Essais" not in push_service.calls[0]["body"]


def test_headers_of_an_ordinary_and_of_an_urgent_notification(
    push_keys, push_service, technicien, bureau, open_request
):
    Phone(technicien)
    _assigned(technicien, open_request, bureau)
    _assigned(technicien, open_request, bureau, Kind.URGENT)
    ordinary, urgent = (call["headers"] for call in push_service.calls)
    assert ordinary["TTL"] == "86400"
    assert ordinary["Urgency"] == "normal"
    assert urgent["TTL"] == "3600"
    assert urgent["Urgency"] == "high"
    for headers in (ordinary, urgent):
        assert headers["Content-Encoding"] == "aes128gcm"
        assert headers["Authorization"].startswith("vapid t=")
        assert headers["Authorization"].endswith(f", k={push_keys}")
    assert all(call["timeout"] == push.TIMEOUT for call in push_service.calls)


# Réponses des services --------------------------------------------------------------------------


@pytest.mark.parametrize("status", [200, 201, 202])
def test_success_is_noted_on_the_device(push_keys, technicien, bureau, open_request, status):
    phone = Phone(technicien)
    with push.use_transport(FakePushService(status)):
        _assigned(technicien, open_request, bureau)
    phone.device.refresh_from_db()
    assert phone.device.last_success_at is not None
    assert phone.device.last_failure_at is None


@pytest.mark.parametrize("status", [404, 410])
def test_a_device_the_service_no_longer_knows_is_removed(
    push_keys, technicien, bureau, open_request, status
):
    phone = Phone(technicien)
    with push.use_transport(FakePushService(status)):
        _assigned(technicien, open_request, bureau)
    assert not Device.objects.filter(pk=phone.device.pk).exists()


@pytest.mark.parametrize("status", [301, 400, 413, 429, 500, OSError("hors ligne"), TimeoutError()])
def test_any_other_answer_is_a_failure_and_the_device_stays(
    push_keys, technicien, bureau, open_request, status
):
    phone = Phone(technicien)
    with push.use_transport(FakePushService(status)):
        _assigned(technicien, open_request, bureau)
    phone.device.refresh_from_db()
    assert phone.device.last_failure_at is not None
    assert phone.device.last_success_at is None
    assert phone.device.failing


def test_an_address_refused_since_is_never_called(push_service, technicien, bureau, open_request):
    phone = Phone(technicien)
    Device.objects.filter(pk=phone.device.pk).update(endpoint="https://192.0.2.10/push")
    _assigned(technicien, open_request, bureau)
    assert push_service.calls == []
    phone.device.refresh_from_db()
    assert phone.device.last_failure_at is not None


def test_without_server_keys_nothing_is_sent(technicien, bureau, open_request):
    Phone(technicien)
    service = FakePushService()
    with push.use_transport(service):
        notes = _assigned(technicien, open_request, bureau)
        assert push.deliver([note.pk for note in notes]) == push.Report()
    assert service.calls == []


def test_each_device_of_the_recipient_gets_it_and_nobody_else(
    push_service, technicien, technicien_b, bureau, open_request
):
    Phone(technicien, 1)
    Phone(technicien, 2)
    Phone(technicien_b, 3)
    _assigned(technicien, open_request, bureau)
    assert sorted(call["url"] for call in push_service.calls) == [
        ENDPOINT.format(1),
        ENDPOINT.format(2),
    ]


def test_an_inactive_recipient_gets_nothing(push_service, technicien, bureau, open_request):
    Phone(technicien)
    notes = _assigned(technicien, open_request, bureau)
    push_service.calls.clear()
    type(technicien).objects.filter(pk=technicien.pk).update(is_active=False)
    assert push.deliver([note.pk for note in notes]).sent == 0
    assert push_service.calls == []


def test_eight_at_a_time_at_most(push_keys, technicien, bureau, open_request):
    for number in range(12):
        Phone(technicien, number)
    lock, running = threading.Lock(), [0, 0]

    def service(url, headers, body, timeout):
        with lock:
            running[0] += 1
            running[1] = max(running[1], running[0])
        time.sleep(0.05)
        with lock:
            running[0] -= 1
        return 201

    notes = _created(technicien, open_request, bureau)
    with push.use_transport(service):
        report = push.deliver([note.pk for note in notes])
    assert report.sent == 12
    assert 1 < running[1] <= push.PARALLEL


def test_a_service_too_slow_counts_as_a_failure(
    push_keys, technicien, bureau, open_request, monkeypatch
):
    phone = Phone(technicien)
    monkeypatch.setattr(push, "DEADLINE", 0.2)
    release = threading.Event()

    def stuck(url, headers, body, timeout):
        release.wait(timeout=5)
        return 201

    notes = _created(technicien, open_request, bureau)
    with push.use_transport(stuck):
        try:
            report = push.deliver([note.pk for note in notes])
        finally:
            release.set()
    assert report.failed == 1
    phone.device.refresh_from_db()
    assert phone.device.last_failure_at is not None


def test_the_log_has_numbers_only(push_service, technicien, bureau, open_request, caplog):
    Phone(technicien)
    with caplog.at_level(logging.INFO, logger="apps.notifications.push"):
        _assigned(technicien, open_request, bureau)
    assert "1 envoyées, 0 en échec, 0 appareils retirés" in caplog.text
    assert "fcm.googleapis.com" not in caplog.text
    assert open_request.number not in caplog.text


def test_the_test_notification_goes_to_that_device_only(push_service, technicien, technicien_b):
    phone = Phone(technicien, 1)
    Phone(technicien, 2)
    assert push.deliver_test(phone.device.pk).sent == 1
    assert len(push_service.calls) == 1
    assert phone.read(push_service.calls[0]) == {
        "body": push.TEST_TEXT,
        "url": reverse("notifications:devices"),
        "tag": "fildeau-essai",
    }


# Envoi après la validation, hors de la requête (R12) ---------------------------------------------


def _push_threads():
    return [thread for thread in threading.enumerate() if thread.name == "push"]


@pytest.mark.django_db(transaction=True)
def test_the_page_answers_before_the_service_and_the_thread_notes_the_result(
    push_keys, technicien, login_client, monkeypatch
):
    monkeypatch.setattr(push._state, "inline", False)
    phone = Phone(technicien)
    started, release = threading.Event(), threading.Event()

    def slow(url, headers, body, timeout):
        started.set()
        release.wait(timeout=10)
        return 201

    url = reverse("notifications:test", args=[phone.device.pk])
    with push.use_transport(slow):
        response = login_client(technicien).post(url)
        assert response.status_code == 302
        assert started.wait(timeout=5)
        phone.device.refresh_from_db()
        assert phone.device.last_success_at is None
        release.set()
        for thread in _push_threads():
            thread.join(timeout=10)
    phone.device.refresh_from_db()
    assert phone.device.last_success_at is not None


@pytest.mark.django_db(transaction=True)
def test_two_trials_at_once_then_the_page_says_to_wait(
    push_keys, technicien, login_client, monkeypatch
):
    """D-883 : deux essais à la fois au plus ; la place est rendue à la fin de l'envoi."""
    monkeypatch.setattr(push._state, "inline", False)
    phone = Phone(technicien)
    release, calls = threading.Event(), []

    def slow(url, headers, body, timeout):
        calls.append(url)
        release.wait(timeout=10)
        return 201

    url = reverse("notifications:test", args=[phone.device.pk])
    client = login_client(technicien)
    with push.use_transport(slow):
        try:
            said = [client.post(url, follow=True).content.decode() for _ in range(5)]
            assert push.start_test(phone.device.pk) is None
        finally:
            release.set()
            for thread in _push_threads():
                thread.join(timeout=10)
        assert ["Des essais sont déjà en cours" in page for page in said] == [False] * 2 + [
            True
        ] * 3
        assert len(calls) == push.MAX_TESTS
        assert not push.tests_busy()


def test_a_failed_trial_gives_its_place_back(push_keys, technicien, monkeypatch):
    def broken(device_id):
        raise OSError

    monkeypatch.setattr(push, "deliver_test", broken)
    for _ in range(push.MAX_TESTS + 1):
        push.start_test(1)
    assert not push.tests_busy()


# Une tâche du serveur (relève des bons, entretiens du matin) finit juste après avoir écrit ses
# notifications : l'envoi ne commence qu'une fois le programme en train de s'arrêter.
ENDING_TASK = """
import threading
from types import SimpleNamespace

import django

django.setup()
from apps.notifications import push


class NoRows:
    def filter(self, **found):
        return self

    def update(self, **values):
        return 0

    def delete(self):
        return 0


def late(jobs):
    threading.main_thread().join()
    print(push._send(jobs, None).sent)


push.Device = SimpleNamespace(objects=NoRows())
push._post = lambda *job: 201
push._spawn(late, [(SimpleNamespace(pk=rank), b"", False) for rank in range(12)])
"""


def test_a_task_that_ends_still_sends_its_alerts():
    done = subprocess.run(  # noqa: S603  # nosec B603 : interpréteur et texte fixes
        [sys.executable, "-c", ENDING_TASK], capture_output=True, text=True, timeout=60, check=True
    )
    assert done.stdout.strip() == "12", done.stderr


@pytest.mark.django_db(transaction=True)
def test_nothing_is_sent_when_the_transaction_is_cancelled(
    push_keys, technicien, bureau, open_request
):
    Phone(technicien)
    service = FakePushService()
    with push.use_transport(service), pytest.raises(RuntimeError), transaction.atomic():
        services.notify([technicien], Kind.ASSIGNED, actor=bureau, intervention=open_request)
        raise RuntimeError
    assert service.calls == []
    assert not Notification.objects.exists()
