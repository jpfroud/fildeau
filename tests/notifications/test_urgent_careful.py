"""Urgences : renvoi à qui n'intervient plus, jour écrit au technicien, alerte en échec
(D-901, D-903). Données fictives."""

from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.notifications import push, services, urgent
from apps.notifications.models import Device, Notification, UrgentDispatch
from tests import factories
from tests.locks import race
from tests.notifications.test_services import ANDROID, POINT, SIXTEEN
from tests.notifications.test_urgent import _send

pytestmark = pytest.mark.django_db


@pytest.fixture
def dispatch(bureau, technicien):
    job = factories.intervention(bureau, priority="urgent")
    return _send(job, technicien, bureau).dispatch


def test_who_no_longer_works_gets_no_resend(login_client, bureau, technicien, dispatch):
    page = reverse("interventions:detail", args=[dispatch.intervention.number])
    resend = reverse("notifications:resend", args=[dispatch.pk])
    client = login_client(bureau)
    assert resend in client.get(page).content.decode()
    technicien.is_active = False
    technicien.save()
    shown = client.get(page).content.decode()
    assert resend not in shown and "Nouvel envoi" in shown
    count = Notification.objects.count()
    with pytest.raises(ValidationError, match="Nouvel envoi"):
        urgent.resend(dispatch.pk, actor=bureau)
    assert Notification.objects.count() == count


def test_the_box_never_says_today_after_a_move(login_client, bureau, technicien, dispatch):
    job = dispatch.intervention
    url = reverse("field:detail", args=[job.number])
    assert "pour aujourd&#x27;hui à" in login_client(technicien).get(url).content.decode()
    job.refresh_from_db()
    tomorrow = timezone.localdate() + timedelta(1)
    factories.planned(bureau, [technicien], tomorrow, intervention_=job)
    page = login_client(technicien).get(url).content.decode()
    assert "Envoyée par" in page and "pour aujourd" not in page


@pytest.mark.django_db(transaction=True)
def test_a_failed_alert_holds_back_no_other(monkeypatch, bureau, technicien, technicien_b):
    """La première échoue : la seconde est enregistrée, et part vers les appareils."""
    sent = [
        _send(factories.intervention(bureau, priority="urgent"), worker, bureau).dispatch
        for worker in (technicien, technicien_b)
    ]
    UrgentDispatch.objects.update(alert_due_at=timezone.now() - timedelta(minutes=1))
    real, delivered = services.notify, []

    def notify(*args, **kwargs):
        if kwargs["dispatch"].pk == sent[0].pk:
            raise RuntimeError("panne fictive")
        return real(*args, **kwargs)

    monkeypatch.setattr(services, "notify", notify)
    monkeypatch.setattr(push, "deliver", lambda held: delivered.extend(held) or push.Report())
    with pytest.raises(RuntimeError):
        call_command("notifications_tick")
    alerted = [UrgentDispatch.objects.get(pk=row.pk).alerted_at is not None for row in sent]
    assert alerted == [False, True]
    assert delivered


@pytest.mark.django_db(transaction=True)
def test_the_same_device_twice_at_once_is_one_device(technicien):
    values = {"endpoint": "https://fcm.googleapis.com/fcm/send/essai", "user_agent": ANDROID}
    values |= {"p256dh": POINT, "auth": SIXTEEN}
    outcomes = race(
        lambda: services.subscribe(technicien, **values),
        lambda: services.subscribe(technicien, **values),
    )
    assert outcomes["first"].pk == outcomes["second"].pk == Device.objects.get().pk
