"""Ajouter un document à la rubrique (lot F8 ; D-285, FR-004 à FR-007).

Tous les contrôles avant la moindre écriture ; un seul fichier refusé et rien n'est rangé ;
un échec après l'écriture n'en laisse aucune trace sur le disque.
"""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.core.models import AuditEntry
from apps.core.uploads import MEGABYTE
from apps.documents import services
from apps.documents.models import Document, Nature, Target
from tests import factories
from tests import files as test_files

from . import videos

pytestmark = pytest.mark.django_db


def _pdf(name="plan-colonnes.pdf"):
    return test_files.pdf(name)


def _nothing_stored(media):
    assert not Document.objects.exists()
    assert not media.exists() or test_files.stored_files(media) == []


def test_two_pdfs_are_filed_with_an_intervention_office_only(bureau, media):
    intervention = factories.intervention(bureau)
    added = services.add([_pdf("a.pdf"), _pdf("b.pdf")], target=intervention, actor=bureau)
    assert [document.original_name for document in added] == ["a.pdf", "b.pdf"]
    for document in added:
        document.refresh_from_db()
        assert document.intervention == intervention
        assert document.target_kind == Target.INTERVENTION
        assert not document.team_visible and not document.has_prices
        assert document.uploaded_by == bureau
        assert document.file.name.startswith("documents/")
        assert document.file.name.endswith(".pdf")
        assert document.nature == Nature.DOCUMENT
    assert len(test_files.stored_files(media)) == 2
    entries = AuditEntry.objects.filter(action="document.add")
    assert sorted(entries.values_list("new_value", flat=True)) == ["a.pdf", "b.pdf"]
    assert set(entries.values_list("field", flat=True)) == {f"Intervention {intervention.number}"}


@pytest.mark.parametrize("kind", ["company", "building", "location"])
def test_every_target_can_be_chosen(bureau, kind):
    location = factories.location()
    target = {"company": None, "building": location.building, "location": location}[kind]
    (document,) = services.add([_pdf()], target=target, actor=bureau)
    assert document.target == target


def test_a_40_megabyte_video_is_accepted(bureau, media):
    content = videos.mp4(data=b"\x00" * (40 * MEGABYTE))
    (document,) = services.add(
        [videos.upload(content, "visite.mp4")], target=factories.building(), actor=bureau
    )
    assert document.nature == Nature.VIDEO
    assert document.content_type == "video/mp4"
    assert document.file.name.endswith(".mp4")
    assert document.size == len(content)


def test_a_mov_keeps_its_type(bureau):
    upload = videos.upload(videos.mov(), "visite.mov", "video/quicktime")
    (document,) = services.add([upload], target=None, actor=bureau)
    assert document.content_type == "video/quicktime"
    assert document.file.name.endswith(".mov")


def test_label_plan_and_visibility_are_kept(bureau):
    (document,) = services.add(
        [test_files.image("colonnes.png")],
        target=None,
        actor=bureau,
        label="  Plan   des colonnes ",
        is_plan=True,
        team_visible=True,
    )
    assert document.label == "Plan des colonnes"
    assert document.title == "Plan des colonnes"
    assert document.nature == Nature.PLAN
    assert document.team_visible


def test_a_field_worker_is_refused_before_anything(technicien, media):
    with pytest.raises(PermissionDenied):
        services.add([_pdf()], target=None, actor=technicien)
    _nothing_stored(media)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"team_visible": True, "has_prices": True}, "reste au bureau"),
        ({"label": "Plan"}, "un seul fichier"),
        ({"label": "x" * 121}, "120 caractères au plus"),
    ],
)
def test_form_rules_are_checked_by_the_service_too(bureau, media, kwargs, message):
    files = [_pdf("a.pdf"), _pdf("b.pdf")] if "Plan" in kwargs.values() else [_pdf()]
    with pytest.raises(ValidationError, match=message):
        services.add(files, target=None, actor=bureau, **kwargs)
    _nothing_stored(media)


def test_between_one_and_ten_files(bureau, media):
    with pytest.raises(ValidationError, match="au moins un fichier"):
        services.add([], target=None, actor=bureau)
    with pytest.raises(ValidationError, match="10 fichiers au plus"):
        services.add([_pdf(f"{n}.pdf") for n in range(11)], target=None, actor=bureau)
    _nothing_stored(media)


def test_200_megabytes_at_most_per_sending(bureau, media):
    files = []
    for number in range(5):
        upload = _pdf(f"{number}.pdf")
        upload.size = 41 * MEGABYTE
        files.append(upload)
    with pytest.raises(ValidationError, match="200 Mo au plus par envoi"):
        services.add(files, target=None, actor=bureau)
    _nothing_stored(media)


def test_a_video_is_never_a_plan(bureau, media):
    with pytest.raises(ValidationError, match="jamais un plan"):
        services.add([videos.upload(videos.mp4())], target=None, actor=bureau, is_plan=True)
    _nothing_stored(media)


def _heic():
    content = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 32
    return SimpleUploadedFile("photo.heic", content, content_type="image/heic")


def _big_video():
    upload = videos.upload(videos.mp4())
    upload.size = 60 * MEGABYTE
    return upload


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (_big_video, "dépasse 50 Mo"),
        (_heic, "photo HEIC"),
        (lambda: videos.upload(test_files.PDF, "faux.mp4"), "n'est pas une vidéo MP4 ou MOV"),
        (
            lambda: SimpleUploadedFile("notes.txt", b"texte fictif", content_type="text/plain"),
            "ni une vidéo MP4 ou MOV",
        ),
        (lambda: test_files.big_pdf(21), "dépasse 20 Mo"),
        (lambda: test_files.image("photo.pdf"), "ne correspond pas à son contenu"),
    ],
    ids=["video-60-mo", "heic", "faux-mp4", "autre-type", "pdf-21-mo", "mauvaise-extension"],
)
def test_one_refused_file_and_nothing_is_filed(bureau, media, make, message):
    with pytest.raises(ValidationError, match=message):
        services.add([_pdf("bon.pdf"), make()], target=None, actor=bureau)
    _nothing_stored(media)


def test_every_refused_file_is_named(bureau, media):
    with pytest.raises(ValidationError) as caught:
        services.add([_heic(), _pdf(), _big_video()], target=None, actor=bureau)
    assert len(caught.value.messages) == 2
    _nothing_stored(media)


def test_a_failure_after_writing_leaves_no_file(bureau, media, monkeypatch):
    """T9 : la base refuse après l'écriture des fichiers ; aucun fichier ne reste."""

    def broken(*args, **kwargs):
        raise RuntimeError("base indisponible (simulée)")

    monkeypatch.setattr(services, "record", broken)
    with pytest.raises(RuntimeError):
        services.add([_pdf("a.pdf"), _pdf("b.pdf")], target=None, actor=bureau)
    _nothing_stored(media)


def test_a_full_disk_on_the_second_file_erases_the_first(bureau, media, monkeypatch):
    real_save = services.save_upload
    calls = []

    def full_disk(name, uploaded):
        calls.append(name)
        if len(calls) == 2:
            raise OSError("disque plein (simulé)")
        return real_save(name, uploaded)

    monkeypatch.setattr(services, "save_upload", full_disk)
    with pytest.raises(OSError):
        services.add([_pdf("a.pdf"), _pdf("b.pdf")], target=None, actor=bureau)
    _nothing_stored(media)
