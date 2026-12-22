"""Vidéos de la rubrique : structure vérifiée, rien n'est décodé (lot F8 ; research.md R4)."""

import io
import pathlib

import pytest
from django.core.exceptions import ValidationError

from apps.core import video
from apps.core.uploads import MEGABYTE, UNKNOWN_TYPE, check_file
from apps.documents.files import MOV, MP4
from tests import files as test_files
from tests import videos


@pytest.mark.parametrize("brand", sorted(video.MP4_BRANDS))
def test_every_known_mp4_brand_is_accepted(brand):
    checked = video.check(videos.upload(videos.mp4(brand)))
    assert checked.content_type == MP4
    assert checked.original_name == "visite.mp4"


def test_a_mov_is_accepted_under_its_extension():
    checked = video.check(videos.upload(videos.mov(), "visite.MOV", "video/quicktime"))
    assert checked.content_type == MOV
    assert checked.size == len(videos.mov())
    assert len(checked.sha256) == 64


@pytest.mark.parametrize(
    "content",
    [videos.mp4(moov_last=True), videos.fragmented()],
    ids=["description-a-la-fin", "fragments"],
)
def test_description_at_the_end_or_fragments_are_accepted(content):
    assert video.check(videos.upload(content)).content_type == MP4


def test_the_video_recorded_by_the_browser_for_the_e2e_is_accepted():
    """La vidéo de l'E2E (research.md R12) : VP9 dans un MP4 en fragments, écrite par
    l'enregistreur du navigateur ; si le contrôle change, ce test le dit avant l'E2E."""
    content = (pathlib.Path(__file__).parents[1] / "assets" / "une-seconde.mp4").read_bytes()
    assert content[4:12] == b"ftypisom"
    checked = video.check(videos.upload(content, "une-seconde.mp4"))
    assert checked.content_type == MP4
    assert checked.size == len(content)


def test_m4v_is_an_mp4_extension():
    assert video.check(videos.upload(videos.mp4(), "visite.m4v")).content_type == MP4


def test_64_bit_sizes_and_a_last_box_to_the_end_are_understood():
    content = (
        videos.ftyp()
        + videos.box(b"moov", b"\x00" * 40, size=1)
        + videos.box(b"mdat", b"\x00" * 50, size=0)
    )
    assert video.check(videos.upload(content)).content_type == MP4


@pytest.mark.parametrize(
    ("content", "name"),
    [
        (test_files.PDF, "faux.mp4"),
        (test_files.image_bytes(), "photo.mp4"),
        (b"\x00\x00\x00\x18ftypXXXX" + b"\x00" * 16, "inconnue.mp4"),
    ],
    ids=["pdf", "image", "marque-inconnue"],
)
def test_what_is_not_a_known_video_is_refused(content, name):
    with pytest.raises(ValidationError, match="n'est pas une vidéo MP4 ou MOV"):
        video.check(videos.upload(content, name))


@pytest.mark.parametrize("brand", [b"heic", b"heix", b"mif1", b"msf1"])
def test_iphone_photos_are_not_videos(brand):
    with pytest.raises(ValidationError, match="n'est pas une vidéo"):
        video.check(videos.upload(videos.mp4(brand)))


@pytest.mark.parametrize(
    "content",
    [
        videos.mp4()[:-10],
        videos.mp4() + b"\x00\x00\x00",
        videos.mp4() + test_files.PDF,
        videos.ftyp() + videos.box(b"moov", b"\x00" * 8, size=4) + videos.box(b"mdat", b"x"),
        videos.ftyp() + videos.box(b"moov", b"\x00" * 8, size=10**6),
        videos.ftyp() + videos.box(b"mo\x00v", b"\x00" * 8) + videos.box(b"mdat", b"x"),
        videos.box(b"moov", b"\x00" * 8) + videos.ftyp() + videos.box(b"mdat", b"x"),
        videos.ftyp() + videos.box(b"mdat", b"\x00" * 8),
        videos.ftyp() + videos.box(b"moov", b"\x00" * 8),
        videos.box(b"ftyp", b"isom", size=12) + videos.box(b"moov") + videos.box(b"mdat"),
    ],
    ids=[
        "tronquee",
        "reste-trop-court",
        "polyglotte",
        "boite-trop-petite",
        "boite-demesuree",
        "type-illisible",
        "ftyp-pas-en-premier",
        "sans-description",
        "sans-donnees",
        "ftyp-trop-courte",
    ],
)
def test_broken_structures_are_refused(content):
    with pytest.raises(ValidationError, match="n'est pas une vidéo MP4 ou MOV"):
        video.check(videos.upload(content))


@pytest.mark.parametrize(
    ("content", "name"),
    [(videos.mp4(), "visite.mov"), (videos.mov(), "visite.mp4"), (videos.mp4(), "visite")],
)
def test_the_extension_must_match_the_content(content, name):
    with pytest.raises(ValidationError, match="ne correspond pas à son contenu"):
        video.check(videos.upload(content, name))


def test_empty_and_too_large_videos_are_refused():
    with pytest.raises(ValidationError, match="est vide"):
        video.check(videos.upload(b""))
    big = videos.upload(videos.mp4())
    big.size = 50 * MEGABYTE + 1
    with pytest.raises(ValidationError, match="dépasse 50 Mo"):
        video.check(big)


def test_exactly_50_megabytes_is_allowed():
    content = videos.ftyp() + videos.box(b"moov", b"\x00" * 8)
    content += videos.box(b"mdat", b"\x00" * (50 * MEGABYTE - len(content) - 8))
    assert len(content) == 50 * MEGABYTE
    assert video.check(videos.upload(content)).size == 50 * MEGABYTE


class _Counting(io.BytesIO):
    def __init__(self, content):
        super().__init__(content)
        self.read_bytes = 0

    def read(self, size=-1):
        chunk = super().read(size)
        self.read_bytes += len(chunk)
        return chunk


def test_the_structure_is_read_by_jumps_never_the_content():
    content = videos.mp4(data=b"\x00" * (5 * MEGABYTE))
    reader = _Counting(content)
    assert video.box_types(reader, len(content)) == {"ftyp", "moov", "mdat"}
    assert reader.read_bytes <= 3 * 16
    assert reader.tell() == 0


def test_too_many_boxes_are_refused_rather_than_walked_forever():
    content = videos.ftyp() + videos.box(b"free") * (video.MAX_BOXES + 1)
    with pytest.raises(ValidationError):
        video.box_types(io.BytesIO(content), len(content))


# --- Règle partagée par « Documents » et les groupes (lot L7, revue R7, D-518) ---------------


def test_the_switch_sends_a_video_by_content_or_by_name_and_nothing_else():
    assert video.is_video(videos.upload(videos.mp4(), "film.bin"))
    assert video.is_video(videos.upload(b"pas une video", "film.MOV"))
    assert not video.is_video(test_files.pdf())
    assert not video.is_video(test_files.image())


def test_check_upload_runs_the_rule_of_each_kind():
    assert video.check_upload(videos.upload(videos.mp4()), max_size=MEGABYTE).content_type == MP4
    checked = video.check_upload(test_files.pdf(), max_size=MEGABYTE)
    assert checked.content_type == "application/pdf"
    with pytest.raises(ValidationError) as refused:
        video.check_upload(test_files.big_pdf(megabytes=2), max_size=MEGABYTE)
    assert "dépasse" in refused.value.messages[0]


def test_an_unknown_type_gets_the_message_that_names_the_videos():
    """Le message vient d'un code d'erreur de la V1, plus de son texte (revue R7)."""
    with pytest.raises(ValidationError) as refused:
        video.check_upload(test_files.pdf("note.txt", b"simple texte"), max_size=MEGABYTE)
    assert refused.value.messages == [video.UNKNOWN.format(name="note.txt")]


def test_the_v1_marks_its_unknown_type_error_with_a_code():
    with pytest.raises(ValidationError) as refused:
        check_file(test_files.pdf("note.txt", b"simple texte"), max_size=MEGABYTE)
    assert refused.value.code == UNKNOWN_TYPE


def test_a_too_large_video_gets_the_shared_message():
    big = videos.upload(videos.mp4(data=b"\x00" * 64))
    big.size = video.VIDEO_MAX_SIZE + 1
    with pytest.raises(ValidationError) as refused:
        video.check(big)
    assert refused.value.messages == [video.TOO_LARGE_VIDEO.format(name="visite.mp4")]


def test_the_total_of_a_sending_is_capped_at_200_megabytes():
    small = test_files.pdf()
    small.size = 100 * MEGABYTE
    video.check_total([small, small])
    small.size += 1
    with pytest.raises(ValidationError) as refused:
        video.check_total([small, small])
    assert refused.value.messages == [video.TOO_LARGE]


def test_the_saved_name_of_a_video_comes_from_its_recognised_type():
    assert video.extension(MP4) == ".mp4"
    assert video.extension(MOV) == ".mov"
