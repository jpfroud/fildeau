"""Le terrain : démarrer, heures, matériel, compte rendu, fin et renvois (T129, L3).

US4-3 à US4-11, FR-037 à FR-041, FR-047, D-035 à D-040. Le jour du serveur est fixé
(mercredi 16.12.2026) ; la demande a été créée le jeudi précédent.
"""

import threading
import uuid
from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.http import Http404
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.interventions import corrections, fieldwork, photos, services, timekeeping
from apps.interventions.models import (
    Assignment,
    ContinueAccess,
    ContinueReason,
    FieldSubmission,
    Intervention,
    MaterialLine,
    Status,
    TimeEntry,
)
from apps.interventions.planning import Appointment
from tests import factories, field_ends, files

pytestmark = pytest.mark.django_db

ZURICH = ZoneInfo("Europe/Zurich")
CREATED_AT = datetime(2026, 12, 10, 9, tzinfo=ZURICH)
MONDAY = date(2026, 12, 14)
TODAY = date(2026, 12, 16)


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    monkeypatch.setattr(fieldwork, "today", lambda: TODAY)


def _created_earlier(intervention):
    Intervention.objects.filter(pk=intervention.pk).update(created_at=CREATED_AT)
    intervention.refresh_from_db()
    return intervention


@pytest.fixture
def planned(bureau, technicien, technicien_b):
    """Intervention du lundi, à deux intervenants."""
    return _created_earlier(factories.planned(bureau, [technicien, technicien_b], MONDAY))


@pytest.fixture
def other(bureau, technicien):
    """Autre intervention du même technicien, le même jour."""
    return _created_earlier(factories.planned(bureau, [technicien], MONDAY, "apres_midi"))


def _token():
    return uuid.uuid4()


def _journal(intervention, action=None):
    entries = AuditEntry.objects.filter(object_type="intervention", object_id=str(intervention.pk))
    if action:
        entries = entries.filter(action=action)
    return list(entries.order_by("pk"))


def _hours(intervention, actor, start="08:00", end="10:00", **extra):
    values = {"day": MONDAY, "workers": [actor], **extra}
    if start:
        values["start_time"] = time.fromisoformat(start)
    if end:
        values["end_time"] = time.fromisoformat(end)
    return fieldwork.record_hours(intervention, actor=actor, token=_token(), **values)


def _status(intervention):
    intervention.refresh_from_db()
    return intervention.status


# Démarrer -----------------------------------------------------------------------------------


def test_start_puts_the_intervention_in_progress(planned, technicien):
    outcome = fieldwork.start(planned, actor=technicien, token=_token())
    assert outcome.changed and not outcome.replayed
    assert _status(planned) == Status.EN_COURS
    assert planned.version == 3
    assignment = Assignment.objects.get(intervention=planned, worker=technicien)
    assert assignment.started_at is not None
    status = _journal(planned, "intervention.status")[-1]
    assert (status.old_value, status.new_value, status.actor) == (
        "Planifiée",
        "En cours",
        technicien,
    )


def test_starting_again_keeps_the_first_time(planned, technicien, technicien_b):
    fieldwork.start(planned, actor=technicien, token=_token())
    first = Assignment.objects.get(intervention=planned, worker=technicien).started_at
    assert not fieldwork.start(planned, actor=technicien, token=_token()).changed
    assert Assignment.objects.get(intervention=planned, worker=technicien).started_at == first
    # Le collègue démarre aussi : chronomètre commun (lot F6, FR-023), rien n'est noté pour lui.
    outcome = fieldwork.start(planned, actor=technicien_b, token=_token())
    assert not outcome.changed
    assert (outcome.started_by, outcome.started_at) == ("Tom Terrain", first)
    assert Assignment.objects.get(intervention=planned, worker=technicien_b).started_at is None
    assert len(_journal(planned, "intervention.status")) == 2  # À planifier → Planifiée → En cours


def test_the_time_noted_by_start_is_journalised(planned, technicien, technicien_b):
    """Revue de sécurité de L6, R3 (D-069) : qui a démarré, à quelle heure ; une seule fois.
    Le chronomètre est commun (lot F6, FR-023) : le second « Démarrer » ne note rien."""
    fieldwork.start(planned, actor=technicien, token=_token())
    fieldwork.start(planned, actor=technicien, token=_token())
    fieldwork.start(planned, actor=technicien_b, token=_token())
    entries = _journal(planned, "assignment.start")
    assert [(entry.actor, entry.field) for entry in entries] == [(technicien, "Tom Terrain")]
    started = Assignment.objects.get(intervention=planned, worker=technicien).started_at
    assert entries[0].new_value == f"{timezone.localtime(started):%H:%M}"


# Heures -------------------------------------------------------------------------------------


def test_hours_for_myself_and_a_colleague(planned, technicien, technicien_b):
    _hours(planned, technicien, workers=[technicien, technicien_b])
    entries = TimeEntry.objects.filter(intervention=planned).order_by("worker__last_name")
    assert [(e.worker, e.entered_by, e.minutes) for e in entries] == [
        (technicien_b, technicien, 120),
        (technicien, technicien, 120),
    ]
    added = _journal(planned, "time_entry.add")
    assert {entry.field for entry in added} == {"Tom Terrain", "Lou Lavabo"}
    assert added[0].new_value == "lundi 14.12.2026, 08:00–10:00 (2 h)"
    # Premières heures : l'intervention passe « En cours ».
    assert _status(planned) == Status.EN_COURS


def test_a_duration_alone(planned, technicien):
    _hours(planned, technicien, start=None, end=None, duration_minutes=90)
    entry = TimeEntry.objects.get(intervention=planned)
    assert (entry.start_time, entry.duration_minutes, entry.minutes) == (None, 90, 90)


def test_minutes_of_a_day_count_only_my_kept_hours(planned, other, technicien, technicien_b):
    """Minutes saisies du jour, sans les retirées : le compteur « Heures du jour » de l'accueil
    sans l'app des heures (lot F6, ``timekeeping.entered_minutes``)."""
    _hours(planned, technicien, "08:00", "10:00")
    _hours(other, technicien, "13:00", "13:30")
    _hours(other, technicien, "14:00", "15:00")
    _hours(planned, technicien_b, "10:00", "11:00")
    removed = TimeEntry.objects.get(intervention=other, start_time=time(14, 0))
    fieldwork.remove_time_entry(other, removed.pk, actor=technicien)
    assert timekeeping.entered_minutes(technicien, MONDAY) == 150
    assert timekeeping.entered_minutes(technicien_b, MONDAY) == 60
    assert timekeeping.entered_minutes(technicien, date(2026, 12, 15)) == 0


def test_overlap_on_another_intervention_is_refused_without_naming_it(planned, other, technicien):
    _hours(other, technicien, "08:00", "10:00")
    with pytest.raises(ValidationError) as refused:
        _hours(planned, technicien, "09:00", "11:00")
    message = " ".join(refused.value.messages)
    assert "Tom Terrain a déjà des heures de 08:00 à 10:00 le lundi 14.12.2026" in message
    assert other.number not in message
    assert not TimeEntry.objects.filter(intervention=planned).exists()


def test_touching_hours_and_removed_hours_do_not_overlap(planned, other, technicien):
    first = _hours(other, technicien, "08:00", "10:00")
    assert first.changed
    _hours(planned, technicien, "10:00", "12:00")
    entry = TimeEntry.objects.get(intervention=other)
    fieldwork.remove_time_entry(other, entry.pk, actor=technicien)
    _hours(planned, technicien, "08:30", "09:30")
    assert TimeEntry.objects.filter(intervention=planned).count() == 2


def test_more_than_24_hours_a_day_is_refused(planned, other, technicien):
    _hours(other, technicien, start=None, end=None, duration_minutes=23 * 60)
    with pytest.raises(ValidationError, match="plus de 24 heures"):
        _hours(planned, technicien, "08:00", "09:30")
    _hours(planned, technicien, "08:00", "09:00")


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 12, 17), "pas encore passé"),
        (date(2026, 12, 9), "avant la réception de l'intervention"),
    ],
)
def test_day_must_be_between_the_request_and_today(planned, technicien, day, expected):
    with pytest.raises(ValidationError, match=expected):
        _hours(planned, technicien, day=day)
    _hours(planned, technicien, day=TODAY)
    _hours(planned, technicien, day=date(2026, 12, 10))


def test_work_planned_before_it_was_noted_takes_its_hours(bureau, technicien):
    """Recette R18-1 : planifié le lundi 7, noté le jeudi 10 ; les heures du 7 sont acceptées,
    celles du dimanche 6 refusées, avec le premier jour planifié."""
    job = _created_earlier(factories.planned(bureau, [technicien], date(2026, 12, 7)))
    _hours(job, technicien, day=date(2026, 12, 7))
    with pytest.raises(ValidationError, match="avant le premier jour planifié de l'intervention"):
        _hours(job, technicien, day=date(2026, 12, 6))


def test_end_must_follow_start(planned, technicien):
    with pytest.raises(ValidationError, match="fin doit suivre le début"):
        _hours(planned, technicien, "10:00", "09:00")


def test_only_assigned_workers_still_on_the_field(planned, make_user, technicien, technicien_b):
    outsider = make_user("technicien.c", role="technicien", first_name="Max", last_name="Mur")
    with pytest.raises(ValidationError, match="Max Mur"):
        _hours(planned, technicien, workers=[technicien, outsider])
    technicien_b.is_active = False
    technicien_b.save()
    with pytest.raises(ValidationError, match="Lou Lavabo"):
        _hours(planned, technicien, workers=[technicien_b])
    assert not TimeEntry.objects.exists()
    with pytest.raises(ValidationError, match="au moins un intervenant"):
        _hours(planned, technicien, workers=[])


def test_finish_after_start_clears_my_start(planned, technicien):
    fieldwork.start(planned, actor=technicien, token=_token())
    _hours(planned, technicien, from_timer=True)
    assert Assignment.objects.get(intervention=planned, worker=technicien).started_at is None


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_entries_cannot_overlap(bureau, technicien):
    first = _created_earlier(factories.planned(bureau, [technicien], MONDAY))
    second = _created_earlier(factories.planned(bureau, [technicien], MONDAY, "apres_midi"))
    barrier = threading.Barrier(2)
    outcomes, errors = [], []

    def record(intervention, start, end):
        try:
            barrier.wait(timeout=10)
            _hours(Intervention.objects.get(pk=intervention.pk), technicien, start, end)
            outcomes.append("enregistré")
        except ValidationError:
            outcomes.append("refusé")
        except Exception as error:  # remonté par l'assertion ci-dessous
            errors.append(error)
        finally:
            connection.close()

    threads = [
        threading.Thread(target=record, args=(first, "08:00", "10:00")),
        threading.Thread(target=record, args=(second, "09:00", "11:00")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    assert sorted(outcomes) == ["enregistré", "refusé"]
    assert TimeEntry.objects.filter(worker=technicien).count() == 1


def test_author_or_concerned_worker_removes_hours(planned, make_user, technicien, technicien_b):
    _hours(planned, technicien, workers=[technicien_b])
    entry = TimeEntry.objects.get(intervention=planned)
    assert fieldwork.remove_time_entry(planned, entry.pk, actor=technicien_b)
    entry.refresh_from_db()
    assert entry.removed_by == technicien_b and entry.removed_at is not None
    removed = _journal(planned, "time_entry.remove")[-1]
    assert (removed.field, removed.old_value) == ("Lou Lavabo", entry.label)
    # Déjà retirée : rien de plus.
    assert not fieldwork.remove_time_entry(planned, entry.pk, actor=technicien)


def test_others_cannot_remove_hours(planned, bureau, make_user, technicien, technicien_b):
    third = make_user("technicien.c", role="technicien", first_name="Max", last_name="Mur")
    services.plan_intervention(
        planned,
        appointment=Appointment.of(planned),
        workers=[technicien, technicien_b, third],
        version=planned.version,
        actor=bureau,
    )
    _hours(planned, technicien)
    entry = TimeEntry.objects.get(intervention=planned)
    with pytest.raises(Http404):
        fieldwork.remove_time_entry(planned, entry.pk, actor=third)
    with pytest.raises(Http404):
        fieldwork.remove_time_entry(planned, entry.pk + 1000, actor=technicien)
    entry.refresh_from_db()
    assert not entry.is_removed


# Matériel -----------------------------------------------------------------------------------


def _material(intervention, actor, label="Joint 1/2", quantity="2", unit="pce"):
    return fieldwork.add_material(
        intervention,
        actor=actor,
        token=_token(),
        quantity=Decimal(quantity),
        unit=unit,
        label=label,
    )


def test_add_and_remove_own_material(planned, technicien, technicien_b):
    _material(planned, technicien, quantity="1.5", unit="m", label="Tube cuivre 15 mm")
    line = MaterialLine.objects.get(intervention=planned)
    assert str(line) == "1,5 m · Tube cuivre 15 mm"
    assert _journal(planned, "material.add")[-1].new_value == str(line)
    with pytest.raises(Http404):
        fieldwork.remove_material(planned, line.pk, actor=technicien_b)
    assert fieldwork.remove_material(planned, line.pk, actor=technicien)
    line.refresh_from_db()
    assert line.is_removed and line.removed_by == technicien
    assert _journal(planned, "material.remove")[-1].old_value == str(line)


@pytest.mark.parametrize(
    ("quantity", "unit", "label", "expected"),
    [
        ("0", "pce", "Joint", "plus grande que 0"),
        ("-1", "pce", "Joint", "plus grande que 0"),
        ("1", "", "Joint", "unité"),
        ("1", "pce", "  ", "libellé"),
        ("10000000", "pce", "Joint", "trop grande"),
        ("1.555", "pce", "Joint", "deux décimales"),
    ],
)
def test_invalid_material_is_refused(planned, technicien, quantity, unit, label, expected):
    with pytest.raises(ValidationError, match=expected):
        _material(planned, technicien, label=label, quantity=quantity, unit=unit)
    assert not MaterialLine.objects.exists()


def test_suggestions_reveal_nothing_of_other_interventions(
    bureau, planned, other, technicien, technicien_b
):
    elsewhere = _created_earlier(factories.planned(bureau, [technicien_b], MONDAY))
    _material(other, technicien, label="Joint 1/2")
    _material(elsewhere, technicien_b, label="Joint 1/2")
    _material(elsewhere, technicien_b, label="Clé de Mme Exemple")
    _material(other, technicien, label="Mon libellé")
    _material(elsewhere, technicien_b, label="Retiré partout")
    _material(planned, technicien_b, label="Retiré partout")
    for line in MaterialLine.objects.filter(label="Retiré partout"):
        fieldwork.remove_material(line.intervention, line.pk, actor=technicien_b)
    suggestions = fieldwork.material_suggestions(technicien)
    assert suggestions == ["Joint 1/2", "Mon libellé"]
    assert all(isinstance(label, str) for label in suggestions)
    # Le libellé employé une seule fois par un autre n'est proposé qu'à son auteur.
    assert "Clé de Mme Exemple" in fieldwork.material_suggestions(technicien_b)


def test_a_label_written_by_the_office_is_never_suggested_to_the_field(
    bureau, make_user, planned, other, technicien, technicien_b
):
    """Revue de sécurité de L6, R1 (D-068) : un montant écrit par le bureau, même sur deux
    interventions et même sur l'écran du terrain par un compte du bureau qui y travaille,
    n'apparaît jamais chez un technicien. Le bureau garde ses propres libellés."""
    priced = "Joint 1/2 à 12,50 CHF"
    for intervention in (planned, other):
        corrections.add_material(
            intervention,
            actor=bureau,
            version=Intervention.objects.get(pk=intervention.pk).version,
            quantity=Decimal("1"),
            unit="pce",
            label=priced,
        )
    boss = make_user(
        "direction.terrain",
        role="direction",
        is_field_worker=True,
        first_name="Dom",
        last_name="Chef",
    )
    for intervention in (planned, other):
        Assignment.objects.create(intervention=intervention, worker=boss, assigned_by=bureau)
        _material(intervention, boss, label="Robinet 45 CHF")
    for user in (technicien, technicien_b):
        suggestions = fieldwork.material_suggestions(user)
        assert priced not in suggestions
        assert "Robinet 45 CHF" not in suggestions
    assert priced in fieldwork.material_suggestions(bureau)
    assert "Robinet 45 CHF" in fieldwork.material_suggestions(boss)
    # Les saisies des techniciens restent partagées.
    _material(planned, technicien, label="Siphon 32")
    _material(other, technicien, label="Siphon 32")
    assert "Siphon 32" in fieldwork.material_suggestions(technicien_b)


# Compte rendu -------------------------------------------------------------------------------


def _report(intervention, actor, text, base=None):
    intervention.refresh_from_db()
    base = fieldwork.fingerprint(intervention.report) if base is None else base
    return fieldwork.save_report(intervention, actor=actor, token=_token(), text=text, base=base)


def test_report_is_saved_and_journaled(planned, technicien):
    _report(planned, technicien, "Joint changé.\r\nRobinet resserré.  ")
    planned.refresh_from_db()
    assert planned.report == "Joint changé.\nRobinet resserré."
    assert planned.report_updated_by == technicien
    assert planned.report_updated_at is not None
    assert planned.version == 3
    entry = _journal(planned, "intervention.update")[-1]
    assert (entry.field, entry.old_value, entry.new_value) == (
        "report",
        "",
        "Joint changé.\nRobinet resserré.",
    )
    assert not _report(planned, technicien, "Joint changé.\nRobinet resserré.").changed


def test_simultaneous_report_is_never_overwritten(planned, technicien, technicien_b):
    opened = fieldwork.fingerprint("")
    _report(planned, technicien_b, "Texte de Lou.")
    with pytest.raises(fieldwork.ReportConflictError) as conflict:
        _report(planned, technicien, "Texte de Tom.", base=opened)
    assert conflict.value.current == "Texte de Lou."
    assert conflict.value.updated_by == technicien_b
    planned.refresh_from_db()
    assert planned.report == "Texte de Lou."


# Fin de l'intervention ----------------------------------------------------------------------


def test_finish(planned, technicien, technicien_b):
    fieldwork.start(planned, actor=technicien, token=_token())
    fieldwork.start(planned, actor=technicien_b, token=_token())
    field_ends.finish(planned, actor=technicien, token=_token())
    assert _status(planned) == Status.TERMINEE
    assert not Assignment.objects.filter(intervention=planned, started_at__isnull=False).exists()
    status = _journal(planned, "intervention.status")[-1]
    assert (status.old_value, status.new_value) == ("En cours", "Terminée")


def test_to_continue_requires_a_reason(planned, technicien):
    with pytest.raises(ValidationError, match="motif"):
        field_ends.to_continue(planned, actor=technicien, token=_token(), kind="", reason="")
    with pytest.raises(ValidationError, match="Précisez"):
        field_ends.to_continue(
            planned, actor=technicien, token=_token(), kind=ContinueReason.AUTRE, reason=" "
        )
    assert _status(planned) == Status.PLANIFIEE
    field_ends.to_continue(
        planned,
        actor=technicien,
        token=_token(),
        kind=ContinueReason.PIECE_MANQUANTE,
        reason="Vanne 3/4 à commander",
    )
    assert _status(planned) == Status.A_POURSUIVRE
    assert planned.continue_reason_display == "Pièce manquante : Vanne 3/4 à commander"
    reasons = {e.field: e.new_value for e in _journal(planned, "intervention.update")}
    assert reasons == {
        "continue_reason_kind": "Pièce manquante",
        "continue_reason": "Vanne 3/4 à commander",
    }


def _never_decoded():
    raise AssertionError("photo décodée pour une intervention close (D-065)")


def _every_write(intervention, actor, entry, line, photo, *, finished=False):
    """``finished`` : « Terminée » accepte encore un oubli, matériel ou photo (D-809) : ses règles
    ont leurs propres essais (``test_forgotten.py``)."""
    yield lambda: fieldwork.start(intervention, actor=actor, token=_token())
    yield lambda: _hours(intervention, actor, "14:00", "15:00")
    yield lambda: _report(intervention, actor, "Encore un mot.")
    yield lambda: field_ends.finish(intervention, actor=actor, token=_token())
    yield lambda: field_ends.to_continue(
        intervention, actor=actor, token=_token(), kind=ContinueReason.AUTRE, reason="Texte"
    )
    yield lambda: field_ends.to_continue_from(
        intervention,
        _never_decoded,
        actor=actor,
        token=_token(),
        kind=ContinueReason.PIECE_MANQUANTE,
        reason="Vanne",
    )
    yield lambda: fieldwork.remove_time_entry(intervention, entry.pk, actor=actor)
    yield lambda: fieldwork.set_photo_label(intervention, photo.pk, "apres", actor=actor)
    if not finished:
        yield lambda: _material(intervention, actor)
        yield lambda: fieldwork.remove_material(intervention, line.pk, actor=actor)
        yield lambda: fieldwork.remove_photo(intervention, photo.pk, actor=actor)


@pytest.mark.parametrize("ending", ["terminee", "a_poursuivre", "facturee", "annulee"])
def test_nothing_changes_after_the_end(planned, technicien, ending):
    _hours(planned, technicien)
    _material(planned, technicien)
    photo = fieldwork.add_photos(planned, [_photo()], actor=technicien, token=_token()).added[0]
    entry, line = TimeEntry.objects.get(), MaterialLine.objects.get()
    if ending == "terminee":
        field_ends.finish(planned, actor=technicien, token=_token())
    elif ending == "a_poursuivre":
        field_ends.to_continue(
            planned,
            actor=technicien,
            token=_token(),
            kind=ContinueReason.ACCES_IMPOSSIBLE,
            access=ContinueAccess.OCCUPANT_ABSENT,
        )
    else:
        factories.force_status(planned, ending)
    journal = len(_journal(planned))
    expected = Http404 if ending == "annulee" else fieldwork.FieldLockedError
    finished = ending == "terminee"
    for write in _every_write(planned, technicien, entry, line, photo, finished=finished):
        with pytest.raises(expected):
            write()
    assert len(_journal(planned)) == journal
    assert TimeEntry.objects.filter(removed_at__isnull=True).count() == 1
    assert MaterialLine.objects.filter(removed_at__isnull=True).count() == 1


def test_locked_message_never_shows_a_billing_status(planned, technicien):
    factories.force_status(planned, Status.FACTUREE)
    with pytest.raises(fieldwork.FieldLockedError) as locked:
        field_ends.finish(planned, actor=technicien, token=_token())
    message = locked.value.message
    assert "Terminée" in message and "Factur" not in message


def test_each_end_reminder_names_the_page_that_settles_it(planned, technicien):
    assert fieldwork.end_reminders(planned, technicien) == [
        ("Aucune heure n'est saisie.", "hours"),
        (fieldwork.REPORT_EMPTY, "report"),
    ]
    fieldwork.start(planned, actor=technicien, token=_token())
    planned.refresh_from_db()
    # Son propre démarrage se règle par « Terminer », qui reprend le chronomètre.
    assert fieldwork.end_reminders(planned, technicien)[0][1] == "finish"


def test_end_warnings(planned, technicien):
    assert fieldwork.end_warnings(planned, technicien) == [
        "Aucune heure n'est saisie.",
        "Le compte rendu est vide.",
    ]
    fieldwork.start(planned, actor=technicien, token=_token())
    planned.refresh_from_db()
    assert "Vous avez démarré" in fieldwork.end_warnings(planned, technicien)[0]
    _hours(planned, technicien, from_timer=True)
    _report(planned, technicien, "Fait.")
    planned.refresh_from_db()
    assert fieldwork.end_warnings(planned, technicien) == []


# Formulaires renvoyés (D-040) ---------------------------------------------------------------


def test_a_resent_form_records_nothing_twice(planned, technicien):
    token = _token()
    values = {"day": MONDAY, "workers": [technicien], "start_time": time(8), "end_time": time(9)}
    assert not fieldwork.record_hours(planned, actor=technicien, token=token, **values).replayed
    assert fieldwork.record_hours(planned, actor=technicien, token=token, **values).replayed
    assert TimeEntry.objects.count() == 1
    finished = _token()
    field_ends.finish(planned, actor=technicien, token=finished)
    # La réponse s'était perdue : renvoyé, « déjà enregistré » plutôt que « plus modifiable ».
    assert field_ends.finish(planned, actor=technicien, token=finished).replayed
    assert FieldSubmission.objects.filter(intervention=planned).count() == 2


def test_a_token_from_another_form_is_refused(planned, other, technicien):
    token = _token()
    fieldwork.start(other, actor=technicien, token=token)
    with pytest.raises(ValidationError, match="recommencez depuis sa dernière version"):
        fieldwork.start(planned, actor=technicien, token=token)
    assert _status(planned) == Status.PLANIFIEE


def test_a_worker_removed_by_the_office_can_no_longer_write(planned, bureau, technicien):
    services.plan_intervention(
        planned,
        appointment=Appointment.of(planned),
        workers=[planned.assignments.exclude(worker=technicien).get().worker],
        version=planned.version,
        actor=bureau,
    )
    with pytest.raises(Http404):
        _hours(planned, technicien)
    assert not TimeEntry.objects.exists()


def _photo():
    return photos.reduce(files.image("chantier.jpg", "JPEG", (64, 48)))
