"""Récapitulatif, traits et image de la signature, marques calculées (F1, D-191 à D-193).

Le récapitulatif couvre ce qu'aucun passage ne couvre encore (FR-005, R1, R15) ; il ne montre
ni prix, ni facturation, ni motif, ni coordonnées (FR-006) ; son empreinte ne porte que sur la
partie attestée (R20) ; son texte est canonique et se relit (R8, R17). Les traits sont lus
strictement (R4) ; le serveur dessine l'image (D-192).
"""

import io
import json
import uuid
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from PIL import Image

from apps.interventions import corrections, fieldwork, photos, visits
from apps.interventions.models import (
    MAX_SIGNATURE_BYTES,
    Assignment,
    Attachment,
    Intervention,
    MaterialLine,
    TimeEntry,
    VisitOutcome,
)
from tests import factories, field_ends, files

pytestmark = pytest.mark.django_db

ZURICH = ZoneInfo("Europe/Zurich")
MONDAY = date(2026, 12, 14)
TUESDAY = date(2026, 12, 15)
TODAY = date(2026, 12, 16)


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    monkeypatch.setattr(fieldwork, "today", lambda: TODAY)


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def planned(bureau, technicien, technicien_b):
    item = factories.planned(bureau, [technicien, technicien_b], MONDAY)
    Intervention.objects.filter(pk=item.pk).update(
        created_at=datetime(2026, 12, 10, 9, tzinfo=ZURICH)
    )
    item.refresh_from_db()
    return item


def _hours(intervention, actor, day=MONDAY, start="08:00", end="10:00", workers=None, **extra):
    values = {"day": day, "workers": workers or [actor], **extra}
    if start:
        values |= {"start_time": time.fromisoformat(start), "end_time": time.fromisoformat(end)}
    return fieldwork.record_hours(intervention, actor=actor, token=uuid.uuid4(), **values)


def _material(intervention, actor, quantity="1.5", unit="m", label="Tube cuivre 15 mm"):
    return fieldwork.add_material(
        intervention, actor=actor, token=uuid.uuid4(), quantity=quantity, unit=unit, label=label
    )


def _photo(intervention, actor, name="chantier.jpg"):
    reduced = photos.reduce(files.image(name, "JPEG", (64, 48)))
    return fieldwork.add_photos(intervention, [reduced], actor=actor, token=uuid.uuid4())


def _report(intervention, actor, text):
    base = fieldwork.fingerprint(Intervention.objects.get(pk=intervention.pk).report)
    fieldwork.save_report(intervention, actor=actor, token=uuid.uuid4(), text=text, base=base)


def _summary(intervention):
    return visits.build_summary(Intervention.objects.get(pk=intervention.pk))


# Récapitulatif ------------------------------------------------------------------------------


def test_the_summary_shows_what_no_visit_covers_day_by_day(planned, technicien, technicien_b):
    _hours(planned, technicien, TUESDAY, "13:00", "14:30")
    _hours(planned, technicien, MONDAY, workers=[technicien, technicien_b])
    _hours(planned, technicien_b, MONDAY, start="", duration_minutes=45)
    _material(planned, technicien)
    _photo(planned, technicien)
    _report(planned, technicien, "Joint remplacé.\nAucune fuite.")
    summary, covered = _summary(planned)
    labels = [(row.day, row.worker, row.start, row.minutes) for row in summary.hours]
    names = sorted([technicien, technicien_b], key=lambda u: (u.last_name, u.first_name))
    first, second = (user.display_name for user in names)
    assert labels[-1] == (TUESDAY, technicien.display_name, "13:00", 90)
    assert [row[0] for row in labels] == [MONDAY, MONDAY, MONDAY, TUESDAY]
    assert {row[1] for row in labels[:3]} == {first, second}
    assert summary.total_minutes == 120 + 120 + 45 + 90
    assert {row.worker: row.minutes for row in summary.totals} == {
        technicien.display_name: 210,
        technicien_b.display_name: 165,
    }
    assert [str(row) for row in summary.material] == ["1,5 m · Tube cuivre 15 mm"]
    assert summary.photos == 1
    assert summary.report == "Joint remplacé.\nAucune fuite."
    assert summary.workers == tuple(user.display_name for user in names)
    assert (len(covered.hours), len(covered.material), len(covered.photos)) == (4, 1, 1)
    assert summary.title == planned.subject and summary.number == planned.number


def test_the_summary_title_is_the_subject_never_the_description(planned):
    """Montré au client (FR-006, revue de sécurité F1) : la description, texte du bureau, peut
    porter facturation ou coordonnées ; seul l'objet sert de titre au récapitulatif."""
    planned.description = "Facturer au propriétaire, M. Exemple 079 000 00 00. Fuite."
    planned.subject = ""
    summary = visits.build_summary(planned)[0]
    moment = datetime(2026, 12, 14, 10, tzinfo=ZURICH)
    assert summary.title == ""
    assert "Facturer" not in summary.recorded_with(VisitOutcome.TERMINEE, moment).to_json()
    planned.subject = "Fuite à la cuisine"
    assert visits.build_summary(planned)[0].title == "Fuite à la cuisine"


def test_removed_hidden_and_covered_things_are_left_out(planned, technicien, bureau):
    kept = _hours(planned, technicien).added[0]
    gone = _hours(planned, technicien, start="11:00", end="12:00").added[0]
    fieldwork.remove_time_entry(planned, gone.pk, actor=technicien)
    shown = _photo(planned, technicien).added[0]
    hidden = _photo(planned, technicien, "cachée.jpg").added[0]
    Attachment.objects.filter(pk=hidden.pk).update(visible_to_field=False)
    summary, covered = _summary(planned)
    assert covered.hours == (kept.pk,) and covered.photos == (shown.pk,)
    field_ends.finish(planned, actor=technicien, token=uuid.uuid4())
    after, covered_after = _summary(planned)
    assert after.hours == () and after.photos == 0 and covered_after.hours == ()


def test_a_summary_never_shows_prices_billing_reasons_or_people(bureau, technicien):
    contact = factories.person(name="Dominique Contact", phone="000 111 22 33")
    item = factories.intervention(
        bureau,
        requester_=factories.requester(name="Régie Secrète SA"),
        onsite_contact=contact,
        work_order_ref="BON-4242",
    )
    text = visits.build_summary(item)[0].recorded_with("terminee", datetime.now(ZURICH)).to_json()
    for secret in ("Régie Secrète", "Dominique", "000 111", "BON-4242", "facture", "prix"):
        assert secret not in text


def test_the_fingerprint_covers_the_attested_part_only(planned, technicien, bureau, make_user):
    _hours(planned, technicien)
    before = _summary(planned)[0].fingerprint()
    Intervention.objects.filter(pk=planned.pk).update(subject="Objet changé")
    Assignment.objects.create(
        intervention=planned, worker=make_user("tech3", role="technicien"), assigned_by=bureau
    )
    assert _summary(planned)[0].fingerprint() == before
    _report(planned, technicien, "Texte ajouté.")
    assert _summary(planned)[0].fingerprint() != before


def test_the_recorded_text_is_canonical_and_reads_back(planned, technicien):
    _hours(planned, technicien)
    _hours(planned, technicien, start="", duration_minutes=30)
    _material(planned, technicien, quantity="2", unit="pce", label="Joint « fibre »")
    summary = _summary(planned)[0].recorded_with(
        VisitOutcome.A_POURSUIVRE, datetime(2026, 12, 16, 15, 30, tzinfo=ZURICH)
    )
    text = summary.to_json()
    data = json.loads(text)
    assert text == json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert data["attested"]["material"][0]["quantity"] == "2"  # du texte, jamais un nombre
    assert data["recorded_at"] == "2026-12-16T15:30:00+01:00"
    again = visits.Summary.from_json(text)
    assert again == summary
    assert again.outcome_line == "Travaux à poursuivre"
    assert again.hours[1].label.endswith("30 min")


def test_an_unknown_summary_version_is_refused():
    with pytest.raises(ValueError, match="version inconnue"):
        visits.Summary.from_json('{"version":2}')


def test_an_empty_visit_has_an_empty_summary(planned):
    summary, covered = _summary(planned)
    assert (summary.hours, summary.material, summary.photos, summary.report) == ((), (), 0, "")
    assert summary.total == "Aucune"
    assert covered == visits.Covered()


# Traits de la signature ---------------------------------------------------------------------

LINE = [[x, 200] for x in range(100, 400, 20)]  # 15 points, 280 de long


def _raw(*strokes):
    return json.dumps(list(strokes))


def test_valid_strokes_are_read_as_integer_points():
    strokes = visits.parse_strokes(_raw(LINE, [[500, 100], [520, 300]]))
    assert len(strokes) == 2 and strokes[0][0] == (100, 200)


@pytest.mark.parametrize(
    "raw",
    [
        "x" * (visits.MAX_STROKES_CHARS + 1),
        "pas du JSON",
        "[" * 50_000 + "]" * 50_000,  # imbrication trop profonde
        '{"0": [[1, 2]]}',
        "[]",
        _raw([]),
        _raw([[True, 1]] + LINE),  # booléens refusés (R4)
        _raw([[1.5, 2]] + LINE),
        _raw([[1, 2, 3]] + LINE),
        _raw([[-1, 2]] + LINE),
        _raw([[1001, 2]] + LINE),
        _raw([[1, 401]] + LINE),
        _raw(*([[1, 2]] for _ in range(visits.MAX_STROKES + 1))),
        _raw([[x % 1000, 1] for x in range(visits.MAX_POINTS + 1)]),
        "[[[" + "9" * 5000 + ", 1]]]",
    ],
)
def test_unreadable_strokes_are_refused_cleanly(raw):
    with pytest.raises(ValidationError) as error:
        visits.parse_strokes(raw)
    assert error.value.messages == [visits.SIGNATURE_UNREADABLE]


def test_missing_strokes_ask_for_a_signature():
    with pytest.raises(ValidationError) as error:
        visits.parse_strokes("")
    assert error.value.messages == [visits.SIGNATURE_MISSING]


@pytest.mark.parametrize(
    "strokes",
    [
        [LINE[:9]],  # 9 points
        [[[100, 100], [101, 100]] for _ in range(6)],  # 12 points, presque immobiles
    ],
)
def test_a_signature_too_short_is_refused(strokes):
    with pytest.raises(ValidationError) as error:
        visits.parse_strokes(json.dumps(strokes))
    assert error.value.messages == [visits.SIGNATURE_TOO_SHORT]


def test_the_server_draws_a_small_grey_png():
    data = visits.render(visits.parse_strokes(_raw(LINE, [[600, 50]] * 1)))
    assert data.startswith(b"\x89PNG") and len(data) <= MAX_SIGNATURE_BYTES
    image = Image.open(io.BytesIO(data))
    assert (image.format, image.mode, image.size) == ("PNG", "L", visits.IMAGE_SIZE)
    assert image.getextrema()[0] < 100  # des traits sombres
    assert image.getpixel((300, 25)) < 200  # le point seul est visible


# Marques calculées --------------------------------------------------------------------------


def test_an_office_correction_marks_the_covering_visit(planned, technicien, bureau):
    entry = _hours(planned, technicien).added[0]
    line = _material(planned, technicien).added[0]
    field_ends.finish(planned, actor=technicien, token=uuid.uuid4())
    visit = planned.visits.get()
    assert visits.corrections(planned) == {}
    planned.refresh_from_db()
    new = corrections.correct_hours(
        planned,
        entry.pk,
        actor=bureau,
        version=planned.version,
        day=MONDAY,
        start_time=time(8),
        end_time=time(11),
    )
    assert new.visit_id == visit.pk  # la nouvelle ligne garde le passage
    marks = visits.corrections(planned)
    assert list(marks) == [visit.pk] and marks[visit.pk].by == bureau
    first_at = marks[visit.pk].at
    planned.refresh_from_db()
    corrections.remove_material(planned, line.pk, actor=bureau, version=planned.version)
    assert visits.corrections(planned)[visit.pk].at == first_at  # le premier retrait


def test_lines_added_after_the_last_visit_are_flagged(planned, technicien, bureau):
    before = _hours(planned, technicien).added[0]
    assert not visits.added_after_last_visit(before, has_visits=False)
    field_ends.finish(planned, actor=technicien, token=uuid.uuid4())
    planned.refresh_from_db()
    added = corrections.add_material(
        planned, actor=bureau, version=planned.version, quantity="1", unit="pce", label="Joint"
    )
    before.refresh_from_db()
    assert visits.added_after_last_visit(added, has_visits=True)
    assert not visits.added_after_last_visit(before, has_visits=True)
    assert MaterialLine.objects.get(pk=added.pk).visit_id is None
    assert TimeEntry.objects.get(pk=before.pk).visit_id is not None
