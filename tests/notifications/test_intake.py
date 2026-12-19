"""Bons reçus (spec 009, D-239) : le bureau est prévenu de chaque réception, après la
validation ; une notification par dépôt ou par e-mail ; jamais la personne qui a déposé, jamais
un technicien ; vers l'appareil « Bon reçu » seulement.
"""

import json
import logging

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.intake import notify, services
from apps.intake.models import Problem, Source
from apps.notifications import push
from apps.notifications import services as notifications
from apps.notifications.models import Kind, Notification
from tests.intake import samples

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def committed(django_capture_on_commit_callbacks):
    """Les notifications des bons partent après la validation (D-239)."""

    def run(action, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return action(*args, **kwargs)

    return run


@pytest.fixture
def other_bureau(make_user):
    return make_user("bureau.second", role="bureau", first_name="Lou", last_name="Lavabo")


def _files(count: int = 1) -> list:
    """Bons fictifs distincts (un même e-mail ne garde pas deux fois le même fichier)."""
    return [
        services.prepare(
            SimpleUploadedFile(
                f"bon-{index}.pdf",
                samples.bon_pdf(reference=f"BT-2026-{index:04d}"),
                "application/pdf",
            )
        )
        for index in range(count)
    ]


def _envelope(key: str = "message-fictif-1") -> services.Envelope:
    return services.Envelope(
        sender="regie@example.test", subject="Bon n° 4711, M. Dupont", message_key=key
    )


def _texts(user) -> list[str]:
    notes = Notification.objects.filter(recipient=user).order_by("pk")
    return list(notes.values_list("text", flat=True))


def test_a_deposit_notifies_the_rest_of_the_office(
    committed, bureau, other_bureau, direction, technicien
):
    committed(services.store, _files(), source=Source.DEPOT, actor=bureau)
    who = notifications.name_of(bureau)
    assert _texts(direction) == [f"Bon déposé par {who}"]
    assert _texts(other_bureau) == [f"Bon déposé par {who}"]
    assert _texts(bureau) == []
    assert _texts(technicien) == []


def test_an_email_notifies_the_whole_office_once(
    committed, bureau, other_bureau, direction, technicien
):
    committed(services.store, _files(3), source=Source.EMAIL, envelope=_envelope())
    for person in (bureau, other_bureau, direction):
        assert _texts(person) == ["3 bons reçus par e-mail"]
    assert _texts(technicien) == []
    # Ni l'expéditeur ni l'objet de l'e-mail : la cloche dit seulement qu'un bon est arrivé.
    assert not Notification.objects.filter(text__contains="Dupont").exists()
    assert not Notification.objects.filter(text__contains="regie@").exists()


def test_one_file_by_email_and_a_line_to_check(committed, bureau):
    committed(services.store, _files(), source=Source.EMAIL, envelope=_envelope())
    committed(services.store_problem, Problem.NO_ATTACHMENT, envelope=_envelope("message-fictif-2"))
    assert _texts(bureau) == ["Bon reçu par e-mail", "Bon reçu par e-mail, à vérifier"]


def test_inactive_accounts_get_nothing(committed, bureau, other_bureau):
    other_bureau.is_active = False
    other_bureau.save(update_fields=["is_active"])
    committed(services.store, _files(), source=Source.EMAIL, envelope=_envelope())
    assert _texts(bureau) == ["Bon reçu par e-mail"]
    assert _texts(other_bureau) == []


def test_nothing_when_the_reception_is_cancelled(committed, bureau):
    """Un e-mail déjà reçu par une autre relève (contrainte unique) : ni bon ni notification."""
    committed(services.store, _files(), source=Source.EMAIL, envelope=_envelope())
    with pytest.raises(IntegrityError):
        committed(services.store, _files(), source=Source.EMAIL, envelope=_envelope())
    assert _texts(bureau) == ["Bon reçu par e-mail"]


def test_nothing_when_the_mailbox_transaction_rolls_back(
    django_capture_on_commit_callbacks, bureau
):
    """La relève enregistre les bons et la ligne « à vérifier » d'un e-mail en une transaction :
    annulée après les bons, elle ne prévient personne."""
    with (
        pytest.raises(RuntimeError),
        django_capture_on_commit_callbacks(execute=True),
        transaction.atomic(),
    ):
        services.store(_files(), source=Source.EMAIL, envelope=_envelope())
        raise RuntimeError("relève interrompue")
    assert _texts(bureau) == []


def test_the_bell_opens_the_received_orders(committed, bureau, direction):
    committed(services.store, _files(), source=Source.DEPOT, actor=bureau)
    note = Notification.objects.get(recipient=direction)
    assert note.kind == Kind.ORDER_RECEIVED
    assert notifications.rows(direction, [note])[0].url == reverse("intake:inbox")


def test_no_link_for_someone_who_left_the_office(committed, bureau, direction):
    """Une notification reçue au bureau, puis le rôle changé : plus de lien (FR-013)."""
    committed(services.store, _files(), source=Source.DEPOT, actor=bureau)
    note = Notification.objects.get(recipient=direction)
    direction.role = "technicien"
    direction.save(update_fields=["role"])
    assert notifications.rows(direction, [note])[0].url == ""


def test_the_device_text_names_nothing(committed, bureau, direction):
    committed(services.store, _files(), source=Source.EMAIL, envelope=_envelope())
    note = Notification.objects.get(recipient=direction)
    payload = json.loads(push.payload_for(note))
    assert payload["body"] == "Bon reçu"
    for secret in ("Dupont", "regie@", "bon-0.pdf", "4711"):
        assert secret not in json.dumps(payload, ensure_ascii=False)


def test_a_listener_error_keeps_the_orders(committed, bureau, direction, caplog):
    def broken(orders, actor):
        raise RuntimeError("panne fictive")

    notify.register(broken)
    try:
        with caplog.at_level(logging.ERROR, logger="apps.intake.notify"):
            orders = committed(services.store, _files(), source=Source.DEPOT, actor=bureau)
    finally:
        notify._listeners.remove(broken)
    assert orders[0].pk is not None
    assert _texts(direction) == [f"Bon déposé par {notifications.name_of(bureau)}"]
    assert "RuntimeError" in caplog.text
    assert "panne fictive" not in caplog.text
