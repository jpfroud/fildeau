"""Envoi d'un message (US2 ; FR-007 à FR-011, FR-013, D-234, research.md R7, TM-036).

Texte, photos et documents avec les contrôles des pièces jointes de la V1 ; un envoi répété
avec le même jeton ne crée qu'un message ; un refus n'écrit rien et garde le texte saisi.
"""

import io
import json
import uuid

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from apps.chat import display, files, notify, services
from apps.chat.models import Message, MessageFile
from apps.core import office_files, video
from apps.notifications.models import Kind as NotificationKind
from apps.notifications.models import Notification
from tests import factories, videos
from tests.files import big_pdf, image, pdf

pytestmark = pytest.mark.django_db

GPS_IFD = 0x8825
HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 64
JSON = {"HTTP_ACCEPT": "application/json"}


def _post(group, author, text="", uploads=(), token=None):
    return services.post(
        group, author=author, text=text, uploads=uploads, token=token or uuid.uuid4()
    )


def _jpeg_with_position(name="IMG_0001.JPG", size=(3000, 2000)):
    exif = Image.Exif()
    exif.get_ifd(GPS_IFD)[2] = (46.0, 31.0, 0.0)  # latitude fictive
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, format="JPEG", exif=exif)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


def _stored(media) -> list:
    root = media / files.FOLDER
    return sorted(path for path in root.rglob("*") if path.is_file()) if root.exists() else []


# Règles ---------------------------------------------------------------------------------------


def test_a_text_message_is_stored_read_by_its_author_and_dates_the_group(technicien, group):
    posted = _post(group, technicien, text="  Bonjour,\r\nj'arrive.  ")
    message = posted.message
    assert posted.created
    assert message.text == "Bonjour,\nj'arrive."
    group.refresh_from_db()
    assert group.last_message_at == message.created_at
    assert group.memberships.get(user=technicien).last_read_id == message.id


@pytest.mark.parametrize(
    ("text", "error"),
    [("   \r\n ", services.EMPTY), ("x" * 2001, services.TOO_LONG)],
)
def test_an_empty_or_too_long_message_is_refused(technicien, group, text, error):
    with pytest.raises(ValidationError) as found:
        _post(group, technicien, text=text)
    assert found.value.messages == [error]
    assert not Message.objects.exists()


def test_a_message_of_2000_characters_is_accepted(technicien, group):
    assert len(_post(group, technicien, text="é" * 2000).message.text) == 2000


def test_the_same_token_sends_once(technicien, group):
    token = uuid.uuid4()
    first = _post(group, technicien, text="Une fois", token=token)
    again = _post(group, technicien, text="Une fois", token=token)
    assert again.message == first.message
    assert not again.created
    assert Message.objects.count() == 1


def test_a_token_from_another_group_is_refused(bureau, technicien, group):
    token = uuid.uuid4()
    _post(group, technicien, text="Ici", token=token)
    other = factories.chat_group(bureau, technicien, name="Autre groupe")
    with pytest.raises(ValidationError) as found:
        _post(other, technicien, text="Là", token=token)
    assert found.value.messages == [services.STALE_FORM]


def test_a_person_removed_meanwhile_cannot_send(outsider, group):
    with pytest.raises(PermissionDenied):
        _post(group, outsider, text="Je ne suis pas membre")
    assert not Message.objects.exists()


def test_photos_are_reduced_without_position_and_documents_kept(media, technicien, group):
    document = pdf("Devis fictif.pdf")
    message = _post(
        group, technicien, uploads=[_jpeg_with_position(), document, image("plan.png")]
    ).message
    stored = list(message.files.order_by("position"))
    assert [item.original_name for item in stored] == [
        "IMG_0001.jpg",
        "Devis fictif.pdf",
        "plan.jpg",
    ]
    assert [item.content_type for item in stored] == ["image/jpeg", "application/pdf", "image/jpeg"]
    with default_storage.open(stored[0].file.name) as handle, Image.open(handle) as photo:
        assert photo.size == (2048, 1365)
        assert not photo.getexif().get_ifd(GPS_IFD)
    assert stored[0].file.name.startswith("discussions/")
    assert "IMG_0001" not in stored[0].file.name
    assert len(_stored(media)) == 3


@pytest.mark.parametrize(
    ("upload", "fragment"),
    [
        (
            lambda: SimpleUploadedFile("IMG_0002.HEIC", HEIC),
            "«\u00a0IMG_0002.heic\u00a0» est une photo HEIC",
        ),
        (lambda: SimpleUploadedFile("script.pdf", b"<script>alert(1)</script>"), "script.pdf"),
        (lambda: SimpleUploadedFile("vide.pdf", b""), "vide.pdf"),
        (lambda: image("anime.gif", fmt="GIF"), "anime.gif"),
        (lambda: big_pdf(21), "dépasse"),
    ],
    ids=["heic", "not-a-pdf", "empty", "gif", "too-big"],
)
def test_files_refused_by_the_v1_controls_write_nothing(media, technicien, group, upload, fragment):
    with pytest.raises(ValidationError) as found:
        _post(group, technicien, text="Avec un fichier", uploads=[upload()])
    assert any(fragment in text for text in found.value.messages)
    assert not Message.objects.exists()
    assert _stored(media) == []


def test_ten_files_at_most(media, technicien, group):
    with pytest.raises(ValidationError) as found:
        _post(group, technicien, uploads=[pdf(f"bon-{index}.pdf") for index in range(11)])
    assert found.value.messages == [files.TOO_MANY]
    assert _stored(media) == []
    assert _post(group, technicien, uploads=[pdf(f"bon-{i}.pdf") for i in range(10)]).created


def test_files_of_a_refused_write_are_deleted(media, technicien, group):
    def failing(message, recipients, actor):
        raise RuntimeError("auditeur en panne")

    with notify.isolated(message_posted=failing), pytest.raises(RuntimeError):
        _post(group, technicien, text="Avec un plan", uploads=[pdf("plan.pdf")])
    assert not Message.objects.exists()
    assert not MessageFile.objects.exists()
    assert _stored(media) == []


def test_a_replay_with_files_keeps_only_the_first_files(media, technicien, group):
    token = uuid.uuid4()
    _post(group, technicien, uploads=[pdf("plan.pdf")], token=token)
    _post(group, technicien, uploads=[pdf("plan.pdf")], token=token)
    assert MessageFile.objects.count() == 1
    assert len(_stored(media)) == 1


# Qui est prévenu (FR-013) ---------------------------------------------------------------------


def _told(group) -> list[str]:
    notes = Notification.objects.filter(kind=NotificationKind.CHAT_MESSAGE, chat_group=group)
    return sorted(notes.values_list("recipient__username", flat=True))


def test_every_other_member_is_told_except_muted_present_and_inactive(
    bureau, technicien, technicien_b, make_user, group
):
    other = make_user(
        "technicien.d.test", role="technicien", first_name="Camille", last_name="Robinet"
    )
    factories.chat_member(group, other)
    _post(group, technicien, text="Premier")
    assert _told(group) == ["bureau.test", "technicien.b.test", "technicien.d.test"]
    Notification.objects.all().delete()
    services.set_muted(group.memberships.get(user=bureau), True)
    services.seen(group.memberships.get(user=technicien_b))  # conversation ouverte et utilisée
    other.is_active = False
    other.save(update_fields=["is_active"])
    _post(group, technicien, text="Second")
    assert _told(group) == []


# Adresse d'envoi ------------------------------------------------------------------------------


def _send(client, group, **data):
    data.setdefault("token", str(uuid.uuid4()))
    return client.post(reverse("chat:send", args=[group.pk]), data)


def test_the_script_gets_the_new_messages_and_a_new_token(login_client, technicien, bureau, group):
    earlier = factories.chat_message(group, bureau, text="Avant")
    client = login_client(technicien)
    response = client.post(
        reverse("chat:send", args=[group.pk]),
        {"text": "Bien reçu", "token": str(uuid.uuid4()), "apres": earlier.id - 1},
        **JSON,
    )
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    payload = json.loads(response.content)
    assert set(payload) == {"html", "last", "more", "token"}
    assert "Avant" in payload["html"] and "Bien reçu" in payload["html"]
    assert payload["last"] == Message.objects.latest("id").id
    assert payload["more"] is False
    uuid.UUID(payload["token"])


def test_without_script_the_send_returns_to_the_conversation(login_client, technicien, group):
    response = _send(login_client(technicien), group, text="Sans script")
    assert response.status_code == 302
    assert response["Location"] == reverse("chat:conversation", args=[group.pk])
    assert Message.objects.get().text == "Sans script"


def test_a_refused_send_keeps_the_text_and_gives_a_new_token(login_client, technicien, group):
    client = login_client(technicien)
    token = str(uuid.uuid4())
    response = _send(
        client, group, text="Mon texte", token=token, files=[SimpleUploadedFile("x.heic", HEIC)]
    )
    assert response.status_code == 400
    page = response.content.decode()
    assert "Mon texte" in page
    assert "x.heic" in page
    assert 'name="token"' in page
    assert token not in page
    assert not Message.objects.exists()
    response = client.post(
        reverse("chat:send", args=[group.pk]),
        {"text": "x" * 2001, "token": str(uuid.uuid4())},
        **JSON,
    )
    assert response.status_code == 400
    assert json.loads(response.content) == {"errors": [services.TOO_LONG], "writable": True}


def test_a_missing_or_reused_token_asks_to_reload(login_client, technicien, bureau, group):
    client = login_client(technicien)
    response = client.post(reverse("chat:send", args=[group.pk]), {"text": "Sans jeton"}, **JSON)
    assert json.loads(response.content)["errors"] == [services.STALE_FORM]
    token = uuid.uuid4()
    other = factories.chat_group(bureau, technicien, name="Autre groupe")
    _post(other, technicien, text="Déjà envoyé", token=token)
    response = client.post(
        reverse("chat:send", args=[group.pk]), {"text": "Encore", "token": str(token)}, **JSON
    )
    assert response.status_code == 400
    assert json.loads(response.content)["errors"] == [services.STALE_FORM]
    # Le script ajoute « Ouvrir la dernière version » (liste C2, R26-7).
    assert json.loads(response.content)["latest"] is True


def test_sending_to_an_archived_group_is_409(login_client, direction, technicien, group):
    services.archive(group, actor=direction)
    client = login_client(technicien)
    response = client.post(
        reverse("chat:send", args=[group.pk]),
        {"text": "Trop tard", "token": str(uuid.uuid4())},
        **JSON,
    )
    assert response.status_code == 409
    assert json.loads(response.content) == {"errors": [services.ARCHIVED], "writable": False}
    response = _send(client, group, text="Trop tard")
    assert response.status_code == 409
    assert not Message.objects.filter(kind="message").exists()


def test_a_group_archived_while_writing_keeps_the_typed_text(
    login_client, direction, technicien, group
):
    """Cas limite de la spec : archivé pendant qu'un membre écrit, l'envoi est refusé et le texte
    saisi reste à l'écran, à copier (revue GStack) ; plus de zone d'écriture."""
    services.archive(group, actor=direction)
    response = _send(login_client(technicien), group, text="Brouillon <à garder>\npour demain")
    assert response.status_code == 409
    page = response.content.decode()
    assert 'class="chat-kept-text" readonly' in page
    assert "Brouillon &lt;à garder&gt;\npour demain</textarea>" in page
    assert "chat-compose" not in page
    assert not Message.objects.filter(kind="message").exists()


def test_a_refused_files_only_send_to_an_archived_group_keeps_nothing_to_copy(
    login_client, direction, technicien, group
):
    services.archive(group, actor=direction)
    response = _send(login_client(technicien), group, text="   ")
    assert response.status_code in (400, 409)
    assert "chat-kept-text" not in response.content.decode()


# Vidéos (lot L7, US6 ; FR-008, FR-027, D-510, revue R7 et Q1) ----------------------------------


def test_mp4_and_mov_videos_are_kept_as_they_are(media, technicien, group):
    sent = [videos.upload(videos.mp4()), videos.upload(videos.mov(), "IMG_0003.MOV", "")]
    message = _post(group, technicien, uploads=sent).message
    stored = list(message.files.order_by("position"))
    assert [item.content_type for item in stored] == ["video/mp4", "video/quicktime"]
    assert [item.original_name for item in stored] == ["visite.mp4", "IMG_0003.mov"]
    assert [item.is_video for item in stored] == [True, True]
    assert stored[0].file.name.endswith(".mp4") and stored[1].file.name.endswith(".mov")
    assert "visite" not in stored[0].file.name and "IMG_0003" not in stored[1].file.name
    assert stored[1].file.name.startswith("discussions/")
    with default_storage.open(stored[1].file.name) as handle:
        assert handle.read() == videos.mov()
    assert display.preview(message, viewer=technicien) == "Vous : Vidéo"


def _too_big_video():
    upload = videos.upload(videos.mp4(), "longue.mp4")
    upload.size = video.VIDEO_MAX_SIZE + 1
    return upload


@pytest.mark.parametrize(
    ("upload", "expected"),
    [
        (_too_big_video, "La vidéo « longue.mp4 » dépasse 50 Mo : raccourcissez-la"),
        (lambda: SimpleUploadedFile("faux.mp4", factories.FICTITIOUS_PDF), "faux.mp4"),
        (lambda: videos.upload(videos.mp4(), "visite.mov"), "visite.mov"),
        (
            lambda: SimpleUploadedFile("note.txt", b"simple texte"),
            video.UNKNOWN.format(name="note.txt"),
        ),
    ],
    ids=["over-50-mb", "fake-mp4", "contrary-extension", "unknown-type"],
)
def test_refused_videos_write_nothing(media, technicien, group, upload, expected):
    with pytest.raises(ValidationError) as found:
        _post(group, technicien, text="Avec une vidéo", uploads=[upload()])
    assert any(expected in text for text in found.value.messages)
    assert not Message.objects.exists()
    assert _stored(media) == []


def test_200_megabytes_at_most_per_sending_with_the_message_of_documents(media, technicien, group):
    heavy = []
    for index in range(5):
        upload = pdf(f"bon-{index}.pdf")
        upload.size = 41 * 1024 * 1024
        heavy.append(upload)
    with pytest.raises(ValidationError) as found:
        _post(group, technicien, uploads=heavy)
    assert found.value.messages == [video.TOO_LARGE]
    assert _stored(media) == []


def test_an_unknown_type_gets_the_message_of_the_shared_rule(media, technicien, group):
    """Une seule règle des vidéos (D-518) : son message ; « Documents » nomme en plus les
    tableurs, qu'un groupe n'accepte pas (lot L5, D-489)."""
    with pytest.raises(ValidationError) as found:
        _post(group, technicien, uploads=[SimpleUploadedFile("note.txt", b"simple texte")])
    assert found.value.messages == [video.UNKNOWN.format(name="note.txt")]
    with pytest.raises(ValidationError) as in_documents:
        office_files.check(SimpleUploadedFile("note.txt", b"simple texte"))
    assert in_documents.value.messages == [office_files.UNKNOWN.format(name="note.txt")]
