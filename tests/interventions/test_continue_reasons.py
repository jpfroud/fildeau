"""Motifs de « À poursuivre » précisés (T1, US2, [F160], [F162], D-151).

« Pièce manquante » exige une description, « Accès impossible » une raison précise (le
commentaire n'est obligatoire que pour « Autre raison »), « Autre » une précision ; une photo
facultative accompagne chaque motif. Le serveur refuse ce qui manque, formulaire contourné
compris, sans rien enregistrer.
"""

import fcntl
import io
import re
import uuid

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from PIL import Image

from apps.core import decoding
from apps.core.models import AuditEntry
from apps.interventions import fieldwork, photos, services
from apps.interventions.models import (
    Attachment,
    AttachmentKind,
    ContinueAccess,
    ContinueReason,
    Intervention,
    Status,
)
from apps.interventions.planning import Appointment
from tests import factories, field_ends

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def today():
    return timezone.localdate()


@pytest.fixture
def planned(bureau, technicien, today):
    return factories.planned(bureau, [technicien], today)


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


def _token():
    return uuid.uuid4()


def _jpeg(name="piece.jpg", size=(64, 48)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, format="JPEG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


def _photo(name="piece.jpg"):
    return photos.reduce(_jpeg(name))


def _continue(intervention, actor, **values):
    return field_ends.to_continue(intervention, actor=actor, token=_token(), **values)


def _journal(intervention):
    return list(
        AuditEntry.objects.filter(object_type="intervention", object_id=str(intervention.pk))
        .order_by("at", "id")
        .values_list("action", "field", "old_value", "new_value")
    )


def _end(client, intervention, data, **extra):
    """« À poursuivre » sur « Rapport d'intervention » (F1), avec la mention « Client absent »."""
    url = reverse("field:visit", args=[intervention.number])
    values = {
        "token": str(_token()),
        "shown": field_ends.shown(intervention),
        "outcome": "a_poursuivre",
        "proof": "absent",
        **data,
    }
    return client.post(url, values, **extra)


# Règles (serveur) ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("values", "field", "message"),
    [
        ({"kind": ""}, "kind", fieldwork.KIND_REQUIRED),
        ({"kind": "inconnu"}, "kind", fieldwork.KIND_REQUIRED),
        ({"kind": ContinueReason.PIECE_MANQUANTE}, "reason", fieldwork.PIECE_REQUIRED),
        (
            {"kind": ContinueReason.PIECE_MANQUANTE, "reason": "  \n "},
            "reason",
            fieldwork.PIECE_REQUIRED,
        ),
        ({"kind": ContinueReason.ACCES_IMPOSSIBLE}, "access", fieldwork.ACCESS_REQUIRED),
        (
            {"kind": ContinueReason.ACCES_IMPOSSIBLE, "access": "inconnu"},
            "access",
            fieldwork.ACCESS_REQUIRED,
        ),
        (
            {"kind": ContinueReason.ACCES_IMPOSSIBLE, "access": ContinueAccess.AUTRE},
            "reason",
            fieldwork.ACCESS_OTHER_REQUIRED,
        ),
        ({"kind": ContinueReason.AUTRE}, "reason", fieldwork.OTHER_REQUIRED),
        (
            {"kind": ContinueReason.AUTRE, "reason": "x" * (fieldwork.MAX_REASON + 1)},
            "reason",
            "1000 caractères au plus",
        ),
    ],
)
def test_the_server_refuses_an_incomplete_reason(planned, technicien, values, field, message):
    before = _journal(planned)
    with pytest.raises(ValidationError) as refused:
        _continue(planned, technicien, photo=_photo(), **values)
    assert list(refused.value.message_dict) == [field]
    assert message in refused.value.message_dict[field][0]
    planned.refresh_from_db()
    assert planned.status == Status.PLANIFIEE
    assert (planned.continue_reason_kind, planned.continue_photo_id) == ("", None)
    assert not Attachment.objects.exists()
    assert _journal(planned) == before


@pytest.mark.parametrize(
    ("values", "shown"),
    [
        (
            {"kind": ContinueReason.PIECE_MANQUANTE, "reason": "Vanne 3/4"},
            "Pièce manquante : Vanne 3/4",
        ),
        (
            {"kind": ContinueReason.ACCES_IMPOSSIBLE, "access": ContinueAccess.CLE_INDISPONIBLE},
            "Accès impossible (clé non disponible)",
        ),
        (
            {
                "kind": ContinueReason.ACCES_IMPOSSIBLE,
                "access": ContinueAccess.OCCUPANT_ABSENT,
                "reason": "Rappeler le soir",
            },
            "Accès impossible (occupant absent) : Rappeler le soir",
        ),
        (
            {
                "kind": ContinueReason.ACCES_IMPOSSIBLE,
                "access": ContinueAccess.AUTRE,
                "reason": "Chantier voisin",
            },
            "Accès impossible (autre raison) : Chantier voisin",
        ),
        (
            {"kind": ContinueReason.ACCES_IMPOSSIBLE, "access": ContinueAccess.ACCES_REFUSE},
            "Accès impossible (accès refusé)",
        ),
        ({"kind": ContinueReason.AUTRE, "reason": "Attendre le gérant"}, "Attendre le gérant"),
    ],
)
def test_each_complete_reason_is_accepted(planned, technicien, values, shown):
    _continue(planned, technicien, **values)
    planned.refresh_from_db()
    assert planned.status == Status.A_POURSUIVRE
    assert planned.continue_reason_display == shown


def test_the_access_reason_is_ignored_for_another_kind(planned, technicien):
    _continue(
        planned,
        technicien,
        kind=ContinueReason.PIECE_MANQUANTE,
        access=ContinueAccess.CLE_INDISPONIBLE,
        reason="Joint",
    )
    planned.refresh_from_db()
    assert planned.continue_access == ""
    assert planned.continue_reason_display == "Pièce manquante : Joint"


def test_a_photo_joins_the_photos_and_stays_linked_to_the_reason(planned, technicien):
    outcome = _continue(
        planned, technicien, kind=ContinueReason.PIECE_MANQUANTE, reason="Vanne", photo=_photo()
    )
    (photo,) = outcome.added
    planned.refresh_from_db()
    assert planned.continue_photo == photo
    assert (photo.kind, photo.visible_to_field, photo.uploaded_by) == (
        AttachmentKind.PHOTO,
        True,
        technicien,
    )
    assert photo.content_type == "image/jpeg"
    journal = _journal(planned)
    assert ("attachment.add", "photo", "", "piece.jpg") in journal
    assert ("intervention.update", "continue_photo", "", "piece.jpg") in journal
    assert ("intervention.update", "continue_reason_kind", "", "Pièce manquante") in journal
    assert ("intervention.update", "continue_reason", "", "Vanne") in journal


def test_a_new_reason_without_photo_unlinks_the_old_one(planned, bureau, technicien, today):
    _continue(
        planned, technicien, kind=ContinueReason.PIECE_MANQUANTE, reason="Vanne", photo=_photo()
    )
    planned.refresh_from_db()
    old = planned.continue_photo
    services.plan_intervention(
        planned,
        actor=bureau,
        appointment=Appointment(today, today, "matin"),
        workers=[technicien],
        version=planned.version,
    )
    planned.refresh_from_db()
    assert planned.status == Status.PLANIFIEE
    assert planned.continue_photo == old  # gardée pour l'historique (D-035, D-044)
    _continue(
        planned,
        technicien,
        kind=ContinueReason.ACCES_IMPOSSIBLE,
        access=ContinueAccess.OCCUPANT_ABSENT,
    )
    planned.refresh_from_db()
    assert planned.continue_photo is None
    assert Attachment.objects.filter(pk=old.pk, removed_at__isnull=True).exists()
    journal = _journal(planned)
    assert ("intervention.update", "continue_photo", "piece.jpg", "") in journal
    assert (
        "intervention.update",
        "continue_access",
        "",
        "Occupant absent",
    ) in journal


def test_two_photos_with_the_same_name_are_journaled_as_a_change(planned, bureau, technicien):
    _continue(planned, technicien, kind=ContinueReason.AUTRE, reason="A", photo=_photo())
    factories.force_status(planned, Status.PLANIFIEE)
    _continue(planned, technicien, kind=ContinueReason.AUTRE, reason="A", photo=_photo())
    changes = [entry for entry in _journal(planned) if entry[1] == "continue_photo"]
    assert changes == [
        ("intervention.update", "continue_photo", "", "piece.jpg"),
        ("intervention.update", "continue_photo", "piece.jpg", "piece.jpg"),
    ]


def test_a_replayed_form_records_nothing_more(planned, technicien):
    token = _token()
    values = {"kind": ContinueReason.PIECE_MANQUANTE, "reason": "Vanne"}
    first = field_ends.to_continue(planned, actor=technicien, token=token, photo=_photo(), **values)
    again = field_ends.to_continue_from(
        planned, _no_decoding, actor=technicien, token=token, **values
    )
    assert not first.replayed and again.replayed
    assert Attachment.objects.count() == 1


def _no_decoding():
    raise AssertionError("photo décodée sans raison (D-065)")


def test_an_incomplete_reason_never_decodes_the_photo(planned, technicien):
    with pytest.raises(ValidationError):
        field_ends.to_continue_from(
            planned,
            _no_decoding,
            actor=technicien,
            token=_token(),
            kind=ContinueReason.PIECE_MANQUANTE,
            reason="",
        )
    assert _status(planned) == Status.PLANIFIEE


def test_a_closed_intervention_never_decodes_the_photo(planned, technicien):
    factories.force_status(planned, Status.TERMINEE)
    with pytest.raises(fieldwork.FieldLockedError):
        field_ends.to_continue_from(
            planned,
            _no_decoding,
            actor=technicien,
            token=_token(),
            kind=ContinueReason.AUTRE,
            reason="Texte",
        )


def test_a_failure_after_storing_removes_the_photo_file(planned, technicien, monkeypatch, media):
    def broken(*args, **kwargs):
        raise IntegrityError("simulée")

    monkeypatch.setattr(fieldwork, "_store_token", broken)
    with pytest.raises(IntegrityError):
        _continue(planned, technicien, kind=ContinueReason.AUTRE, reason="A", photo=_photo())
    assert not Attachment.objects.exists()
    assert not [path for path in media.rglob("*") if path.is_file()]


def _status(intervention):
    intervention.refresh_from_db()
    return intervention.status


# Base : compatibilité avec la version en service (D-071) ------------------------------------


def test_the_database_accepts_an_access_without_reason_as_the_previous_version_writes(
    planned,
):
    """La version précédente met « Accès impossible » sans raison : aucune contrainte ne le
    refuse pendant la mise en ligne."""
    Intervention.objects.filter(pk=planned.pk).update(
        status=Status.A_POURSUIVRE, continue_reason_kind=ContinueReason.ACCES_IMPOSSIBLE
    )
    planned.refresh_from_db()
    assert planned.continue_reason_display == "Accès impossible"


def test_the_database_refuses_an_unknown_access_reason(planned):
    with pytest.raises(IntegrityError), transaction.atomic():
        Intervention.objects.filter(pk=planned.pk).update(continue_access="inconnu")


def test_an_old_access_reason_keeps_its_comment(planned):
    Intervention.objects.filter(pk=planned.pk).update(
        status=Status.A_POURSUIVRE,
        continue_reason_kind=ContinueReason.ACCES_IMPOSSIBLE,
        continue_reason="Porte fermée",
    )
    planned.refresh_from_db()
    assert planned.continue_reason_display == "Accès impossible : Porte fermée"


# Écran de fin ------------------------------------------------------------------------------


def test_the_end_screen_offers_access_reasons_and_an_optional_photo(field, planned):
    page = field.get(reverse("field:visit", args=[planned.number])).content.decode()
    assert 'enctype="multipart/form-data"' in page
    for value, label in ContinueAccess.choices:
        assert re.search(rf'<input[^>]*name="access"[^>]*value="{value}"', page)
        assert label in page
    assert re.search(r'<input type="file" name="photo"[^>]*data-reduce=""', page)
    assert 'Photo <span class="optional">(facultatif)</span>' in page
    assert '"timeout": 600000' in page
    assert 'class="field continue-access' in page


@pytest.mark.parametrize(
    ("data", "field_name", "message"),
    [
        ({"kind": "piece_manquante"}, "reason", "Décrivez la pièce manquante."),
        ({"kind": "acces_impossible"}, "access", "Choisissez pourquoi l'accès est impossible."),
        (
            {"kind": "acces_impossible", "access": "autre"},
            "reason",
            "Précisez pourquoi l'accès est impossible.",
        ),
        ({"kind": "autre"}, "reason", "Précisez le motif."),
    ],
)
def test_the_end_screen_explains_what_is_missing(field, planned, data, field_name, message):
    response = _end(field, planned, data)
    assert response.status_code == 200
    assert response.context["form"].errors[field_name] == [message]
    assert escape(message) in response.content.decode()
    assert _status(planned) == Status.PLANIFIEE


def test_the_end_screen_records_the_reason_and_the_photo(field, planned):
    response = _end(
        field,
        planned,
        {
            "kind": "piece_manquante",
            "reason": "Siphon de 40",
            "photo": _jpeg("siphon.jpg", (4000, 3000)),
        },
    )
    assert response.status_code == 302
    planned.refresh_from_db()
    assert planned.status == Status.A_POURSUIVRE
    photo = planned.continue_photo
    assert photo.original_name == "siphon.jpg"
    with Image.open(photo.file) as stored:
        assert max(stored.size) == photos.LONGEST_SIDE  # réduite comme les autres photos


def test_a_photo_the_server_cannot_read_is_explained_under_its_field(field, planned):
    response = _end(
        field,
        planned,
        {
            "kind": "autre",
            "reason": "Texte",
            "photo": SimpleUploadedFile("plan.gif", b"GIF89a" + b"\x00" * 32, "image/gif"),
        },
    )
    assert response.status_code == 200
    assert response.context["form"].errors["photo"]
    assert "Choisissez à nouveau votre photo" in response.content.decode()
    assert _status(planned) == Status.PLANIFIEE
    assert not Attachment.objects.exists()


def test_a_busy_server_keeps_the_reason_on_screen(field, planned, monkeypatch, tmp_path):
    lock = tmp_path / "decodage.lock"
    monkeypatch.setattr(decoding, "DECODING_LOCK", lock)
    monkeypatch.setattr(decoding, "DECODING_WAIT", 0.1)
    with open(lock, "a", encoding="utf-8") as other:
        fcntl.flock(other, fcntl.LOCK_EX)  # un autre processus de l'application décode
        response = _end(field, planned, {"kind": "autre", "reason": "Gardée", "photo": _jpeg()})
    assert response.status_code == 200
    (error,) = response.context["form"].errors["photo"]
    assert "Réessayez dans une minute." in error
    assert "Gardée" in response.content.decode()
    assert _status(planned) == Status.PLANIFIEE
    assert not Attachment.objects.exists()


# Lecture du motif ---------------------------------------------------------------------------


def _with_photo(planned, technicien):
    _continue(
        planned,
        technicien,
        kind=ContinueReason.PIECE_MANQUANTE,
        reason="Vanne 3/4",
        photo=_photo("vanne.jpg"),
    )
    planned.refresh_from_db()
    return planned.continue_photo


def test_the_office_reads_the_reason_and_opens_the_photo(office, planned, technicien):
    photo = _with_photo(planned, technicien)
    link = reverse("attachments:photo_open", args=[photo.pk])
    for url in (
        reverse("billing:to_reschedule"),
        reverse("interventions:detail", args=[planned.number]),
        reverse("interventions:plan", args=[planned.number]),
    ):
        page = office.get(url).content.decode()
        assert "Pièce manquante : Vanne 3/4" in page, url
        assert f'href="{link}">Voir la photo' in page, url
    assert office.get(link).status_code == 200


def test_the_technician_reads_the_reason_and_the_photo(field, planned, technicien):
    photo = _with_photo(planned, technicien)
    page = field.get(reverse("field:detail", args=[planned.number])).content.decode()
    # En tête, avec la date du passage (recette R12-1).
    assert re.search(r"À poursuivre depuis le \d\d\.\d\d : pièce manquante, Vanne 3/4\.", page)
    assert f'href="{reverse("attachments:photo_open", args=[photo.pk])}">Voir la photo' in page


def test_a_hidden_or_removed_photo_is_not_offered(field, office, planned, bureau, technicien):
    photo = _with_photo(planned, technicien)
    Attachment.objects.filter(pk=photo.pk).update(visible_to_field=False)
    page = field.get(reverse("field:detail", args=[planned.number])).content.decode()
    assert "Voir la photo" not in page  # masquée par le bureau (D-020)
    assert "Voir la photo" in office.get(reverse("billing:to_reschedule")).content.decode()
    Attachment.objects.filter(pk=photo.pk).update(removed_at=timezone.now(), removed_by=bureau)
    assert "Voir la photo" not in office.get(reverse("billing:to_reschedule")).content.decode()


def test_the_journal_names_the_new_fields(office, planned, technicien):
    _continue(
        planned,
        technicien,
        kind=ContinueReason.ACCES_IMPOSSIBLE,
        access=ContinueAccess.ACCES_REFUSE,
        photo=_photo(),
    )
    page = office.get(reverse("interventions:journal", args=[planned.number])).content.decode()
    assert escape("Raison de l'accès impossible") in page
    assert "Accès refusé" in page
    assert "Photo du motif" in page
