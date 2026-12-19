"""Bons reçus (spec 009, D-239) : le bureau est prévenu de chaque réception, après la
validation ; une notification par dépôt, et une par relève de la boîte des bons avec tous ses
e-mails ; jamais la personne qui a déposé, jamais un technicien ; vers l'appareil « Bon reçu »
seulement.
"""

import json
import logging
from types import SimpleNamespace

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.urls import reverse

from apps.intake import mailbox, notify, services
from apps.intake.models import Problem, Source
from apps.notifications import push
from apps.notifications import services as notifications
from apps.notifications.intake import received_text
from apps.notifications.models import Kind, Notification
from tests.intake import fake_imap, samples

pytestmark = pytest.mark.django_db

SETTINGS = mailbox.Settings("imap.fictif.test", 993, fake_imap.USER, fake_imap.PASSWORD)


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def box():
    return fake_imap.Mailbox()


@pytest.fixture
def connect(box):
    """Boîte IMAP simulée sur 127.0.0.1, comme tests/intake/test_mailbox.py."""
    with fake_imap.serve(box) as connect_:
        yield connect_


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


def _pdf(index: int) -> bytes:
    return samples.bon_pdf(reference=f"BT-2026-{index:04d}")


def _files(count: int = 1) -> list:
    """Bons fictifs distincts (un même e-mail ne garde pas deux fois le même fichier)."""
    return [
        services.prepare(SimpleUploadedFile(f"bon-{index}.pdf", _pdf(index), "application/pdf"))
        for index in range(count)
    ]


def _deposit(committed, actor):
    """Un dépôt comme la vue (``views.upload``) : les bons, puis la réception annoncée."""

    def receive():
        orders = services.store(_files(), source=Source.DEPOT, actor=actor)
        services.announce(orders, actor)
        return orders

    return committed(receive)


def _bon_email(index: int) -> bytes:
    return samples.message(
        samples.pdf_attachment(f"bon-{index}.pdf", _pdf(index)),
        message_id=f"<bon-{index}@regie-fictive.test>",
    )


def _texts(user) -> list[str]:
    notes = Notification.objects.filter(recipient=user).order_by("pk")
    return list(notes.values_list("text", flat=True))


def test_a_deposit_notifies_the_rest_of_the_office(
    committed, login_client, bureau, other_bureau, direction, technicien
):
    sent = [SimpleUploadedFile(f"bon-{i}.pdf", _pdf(i), "application/pdf") for i in range(2)]
    response = committed(login_client(bureau).post, reverse("intake:upload"), {"bons": sent})
    assert response.status_code == 302
    who = notifications.name_of(bureau)
    assert _texts(direction) == [f"2 bons déposés par {who}"]
    assert _texts(other_bureau) == [f"2 bons déposés par {who}"]
    assert _texts(bureau) == []
    assert _texts(technicien) == []


def test_an_email_notifies_the_whole_office_once(
    committed, connect, box, bureau, other_bureau, direction, technicien
):
    bons = [samples.pdf_attachment(f"bon-{index}.pdf", _pdf(index)) for index in range(3)]
    box.add(samples.message(*bons))
    committed(mailbox.fetch, SETTINGS, connect=connect)
    for person in (bureau, other_bureau, direction):
        assert _texts(person) == ["3 bons reçus par e-mail"]
    assert _texts(technicien) == []
    # Ni l'expéditeur ni l'objet de l'e-mail : la cloche dit seulement qu'un bon est arrivé.
    kept = " ".join(Notification.objects.values_list("text", flat=True))
    for secret in ("Gérance", samples.REGIE_EMAIL, samples.REFERENCE):
        assert secret not in kept


def test_bons_and_a_line_of_one_email_make_one_notification(committed, connect, box, bureau):
    """Un bon et une photo HEIC écartée (sa ligne « à vérifier », FR-005) : un seul e-mail, une
    seule notification (revue GStack)."""
    heic = ("photo.heic", samples.heic(), "image/heic")
    box.add(samples.message(samples.pdf_attachment(), heic))
    _, counts = committed(mailbox.fetch, SETTINGS, connect=connect)
    assert counts.text() == "emails=1 bons=1 lignes=1"
    assert _texts(bureau) == ["2 bons reçus par e-mail, dont 1 à vérifier"]


def test_one_relève_makes_one_notification(committed, connect, box, bureau, direction):
    """La première relève reprend les 30 derniers jours, 50 e-mails par passage : une
    notification par relève, pas une par e-mail ni une alerte de l'appareil pour chacun (revue
    GStack)."""
    for index in range(3):
        box.add(_bon_email(index))
    _, counts = committed(mailbox.fetch, SETTINGS, connect=connect)
    assert counts.text() == "emails=3 bons=3 lignes=0"
    assert _texts(bureau) == ["3 bons reçus par e-mail"]
    assert _texts(direction) == ["3 bons reçus par e-mail"]


def test_each_relève_has_its_own_notification_and_none_without_new_email(
    committed, connect, box, bureau
):
    box.add(_bon_email(0))
    committed(mailbox.fetch, SETTINGS, connect=connect)
    committed(mailbox.fetch, SETTINGS, connect=connect)  # rien de nouveau : rien à dire
    box.add(samples.message(message_id="<vide@regie-fictive.test>"))
    committed(mailbox.fetch, SETTINGS, connect=connect)
    assert _texts(bureau) == ["Bon reçu par e-mail", "Bon reçu par e-mail, à vérifier"]


def test_an_email_already_received_by_another_relève_is_not_announced():
    """Contrainte unique (une autre relève l'a pris) : ni bon, ni place dans la notification."""
    envelope = services.Envelope(sender="regie@example.test", message_key="message-fictif-1")
    fetcher = mailbox.Fetcher(SETTINGS)
    fetcher.store(mailbox.Received(prepared=_files()), envelope)
    fetcher.store(mailbox.Received(prepared=_files()), envelope)
    assert len(fetcher.received) == 1
    assert fetcher.counts.text() == "emails=1 bons=1 lignes=0"


def test_nothing_when_the_reception_rolls_back(
    django_capture_on_commit_callbacks, bureau, direction
):
    with (
        pytest.raises(RuntimeError),
        django_capture_on_commit_callbacks(execute=True),
        transaction.atomic(),
    ):
        orders = services.store(_files(), source=Source.DEPOT, actor=bureau)
        services.announce(orders, bureau)
        raise RuntimeError("dépôt interrompu")
    assert _texts(direction) == []


def test_inactive_accounts_get_nothing(committed, bureau, other_bureau, direction):
    other_bureau.is_active = False
    other_bureau.save(update_fields=["is_active"])
    _deposit(committed, direction)
    assert _texts(bureau) == [f"Bon déposé par {notifications.name_of(direction)}"]
    assert _texts(other_bureau) == []


BON = SimpleNamespace(problem="", file="bon.pdf")
LINE = SimpleNamespace(problem=Problem.NO_ATTACHMENT, file="")


@pytest.mark.parametrize(
    ("orders", "text"),
    [
        ([BON], "Bon reçu par e-mail"),
        ([BON, BON, BON], "3 bons reçus par e-mail"),
        ([LINE], "Bon reçu par e-mail, à vérifier"),
        ([LINE, LINE], "2 bons reçus par e-mail, à vérifier"),
        ([BON, LINE, BON], "3 bons reçus par e-mail, dont 1 à vérifier"),
    ],
)
def test_texts_of_a_relève(orders, text):
    assert received_text(orders, None) == text


def test_the_bell_opens_the_received_orders(committed, bureau, direction):
    _deposit(committed, bureau)
    note = Notification.objects.get(recipient=direction)
    assert note.kind == Kind.ORDER_RECEIVED
    assert notifications.rows(direction, [note])[0].url == reverse("intake:inbox")


def test_no_link_for_someone_who_left_the_office(committed, bureau, direction):
    """Une notification reçue au bureau, puis le rôle changé : plus de lien (FR-013)."""
    _deposit(committed, bureau)
    note = Notification.objects.get(recipient=direction)
    direction.role = "technicien"
    direction.save(update_fields=["role"])
    assert notifications.rows(direction, [note])[0].url == ""


def test_the_device_text_names_nothing(committed, connect, box, direction):
    box.add(samples.message(samples.pdf_attachment("bon-4711-dupont.pdf")))
    committed(mailbox.fetch, SETTINGS, connect=connect)
    note = Notification.objects.get(recipient=direction)
    payload = json.loads(push.payload_for(note))
    assert payload["body"] == "Bon reçu"
    sent = json.dumps(payload, ensure_ascii=False)
    for secret in ("Gérance", samples.REGIE_EMAIL, "bon-4711-dupont.pdf", samples.REFERENCE):
        assert secret not in sent


def test_a_listener_error_keeps_the_orders(committed, bureau, direction, caplog):
    def broken(orders, actor):
        raise RuntimeError("panne fictive")

    notify.register(broken)
    try:
        with caplog.at_level(logging.ERROR, logger="apps.intake.notify"):
            orders = _deposit(committed, bureau)
    finally:
        notify._listeners.remove(broken)
    assert orders[0].pk is not None
    assert _texts(direction) == [f"Bon déposé par {notifications.name_of(bureau)}"]
    assert "RuntimeError" in caplog.text
    assert "panne fictive" not in caplog.text
