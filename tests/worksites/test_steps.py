"""Étapes (FR-005, FR-012, FR-013) : ajout, modification, retrait doux, fin et réouverture,
chacune au journal ; deux fins simultanées n'en font qu'une. Moment de l'étape (spec 024)."""

import threading
from datetime import UTC, date, datetime, time, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from apps.core.models import AuditEntry
from apps.worksites import extras, files, services, sheets
from apps.worksites.access import field_documents
from apps.worksites.models import Observation, Step
from tests import files as test_files
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture
def site(bureau):
    return make.worksite(bureau)


def _journal(action, step):
    return AuditEntry.objects.filter(action=action, object_type="worksite_step", object_id=step.pk)


def test_add_and_update_a_step_are_journaled(site, bureau, technicien, technicien_b):
    step = make.step(site, bureau, label="Dépose", team=[technicien])
    assert _journal("worksite.step_add", step).count() == 1
    changed = services.update_step(
        step,
        actor=bureau,
        team=[technicien, technicien_b],
        label="Dépose des appareils",
        start_date=step.start_date,
        end_date=step.end_date + timedelta(days=2),
    )
    assert changed == ["Libellé", "Fin", "Équipe"]
    entries = _journal("worksite.step_update", step)
    assert {entry.field for entry in entries} == {"label", "end_date", "team"}
    team = entries.get(field="team")
    assert (team.old_value, team.new_value) == ("Tom Terrain", "Lou Lavabo, Tom Terrain")


def test_end_before_start_is_refused(site, bureau):
    with pytest.raises(ValidationError, match="ne peut pas précéder"):
        make.step(site, bureau, start=make.today(), end=make.today() - timedelta(days=1))


def test_removal_is_soft_and_refused_when_done_or_used(site, bureau, technicien):
    free = make.step(site, bureau, label="Libre")
    assert services.remove_step(free, actor=bureau)
    assert Step.objects.get(pk=free.pk).removed_at is not None  # rien n'est effacé (B-77)
    assert not services.remove_step(free, actor=bureau)
    done = make.step(site, bureau, label="Faite")
    make.finish(done, bureau)
    with pytest.raises(ValidationError, match="rouvrez-la"):
        services.remove_step(done, actor=bureau)
    with_photo = make.step(site, bureau, label="Photographiée")
    make.photo(site, technicien, step_=with_photo)
    with pytest.raises(ValidationError, match="des photos, des observations"):
        services.remove_step(with_photo, actor=bureau)
    with_note = make.step(site, bureau, label="Commentée")
    Observation.objects.create(worksite=site, step=with_note, text="Mur humide", author=bureau)
    with pytest.raises(ValidationError, match="des photos, des observations"):
        services.remove_step(with_note, actor=bureau)


def test_finish_without_photo_asks_first(site, bureau, technicien):
    step = make.step(site, bureau, team=[technicien])
    outcome = services.finish_step(step, actor=technicien)
    assert outcome.needs_photo and not outcome.done
    step.refresh_from_db()
    assert step.done_at is None  # rien n'a changé
    outcome = services.finish_step(step, actor=technicien, without_photo=True)
    assert outcome.done
    entry = _journal("worksite.step_done", step).get()
    assert entry.field == "sans_photo"
    assert services.finish_step(step, actor=technicien).already


def test_finish_with_photo_needs_no_reminder(site, bureau, technicien):
    step = make.step(site, bureau, team=[technicien])
    make.photo(site, technicien, step_=step)
    assert services.finish_step(step, actor=technicien).done
    assert _journal("worksite.step_done", step).get().field == ""


def test_reopen_returns_the_step_to_its_dates(site, bureau, technicien):
    step = make.step(site, bureau, team=[technicien])
    make.finish(step, technicien)
    assert services.reopen_step(step, actor=technicien)
    step.refresh_from_db()
    assert step.done_at is None and step.done_by is None
    assert not services.reopen_step(step, actor=technicien)
    assert _journal("worksite.step_reopen", step).count() == 1
    assert _journal("worksite.step_done", step).count() == 1  # la fin reste au journal


def test_steps_freeze_once_invoiced_or_cancelled(site, bureau):
    step = make.step(site, bureau)
    make.finish(step, bureau)
    services.set_invoice(site, "FA-2026-17", actor=bureau)
    for gesture in (
        lambda: services.reopen_step(step, actor=bureau),
        lambda: make.step(site, bureau, label="Nouvelle"),
        lambda: services.update_step(step, actor=bureau, label="Autre"),
    ):
        with pytest.raises(ValidationError) as error:
            gesture()
        assert error.value.error_list[0].code == services.INVOICED_CODE
    other = make.worksite(bureau, name="Annulé des Essais")
    other_step = make.step(other, bureau)
    services.cancel(other, actor=bureau)
    with pytest.raises(ValidationError, match="annulé"):
        services.finish_step(other_step, actor=bureau, without_photo=True)


@pytest.mark.django_db(transaction=True)
def test_two_finishes_at_once_record_one(bureau, technicien):
    with transaction.atomic():
        site = make.worksite(bureau)
        step = make.step(site, bureau, team=[technicien])
    results, errors = [], []
    barrier = threading.Barrier(2)

    def finish():
        try:
            barrier.wait()
            with transaction.atomic():
                results.append(services.finish_step(step, actor=technicien, without_photo=True))
        except Exception as error:  # noqa: BLE001 — vérifiée après
            errors.append(error)
        finally:
            connection.close()

    threads = [threading.Thread(target=finish) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sorted((r.done, r.already) for r in results) == [(False, True), (True, False)]
    assert _journal("worksite.step_done", step).count() == 1


# Travaux supplémentaires (lot F7, T011) -------------------------------------------------------


def test_a_step_with_a_current_extra_work_is_not_removed(site, bureau, technicien):
    step = make.step(site, bureau, label="Colonnes", team=[technicien])
    work = extras.add(site, actor=technicien, text="Raccord fictif", step=step)
    with pytest.raises(ValidationError) as refused:
        services.remove_step(step, actor=bureau)
    assert refused.value.messages == [services.STEP_USED]
    assert "travaux supplémentaires" in services.STEP_USED
    extras.remove(work, actor=technicien)
    assert services.remove_step(step, actor=bureau)


def test_photos_of_a_work_count_for_its_step_and_show_with_it(site, bureau, technicien):
    step = make.step(site, bureau, label="Colonnes", team=[technicien])
    assert not services.step_has_photo(step)
    reduced = files.reduce_all([test_files.image(name="vanne.png")])
    extras.add(site, actor=technicien, text="Raccord fictif", step=step, reduced=reduced)
    assert services.step_has_photo(step)
    shown = sheets.sheet(site, bureau, make.today(), field_documents(bureau, site))
    [view] = shown.steps
    assert [photo.name for photo in view.photos] == ["vanne.jpg"]
    assert view.has_extras
    [work] = shown.extras
    assert [photo.name for photo in work.photos] == ["vanne.jpg"]


# Moment de l'étape (spec 024, FR-001, FR-004, FR-007) ----------------------------------------

MONDAY = date(2026, 12, 14)
FRIDAY = MONDAY + timedelta(days=4)


@pytest.fixture
def frozen(monkeypatch):
    # 9 h à Zurich, un lundi : dates et heures fixes, celles des objets créés comprises.
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 14, 8, 0, tzinfo=UTC))


def _with_moment(site, bureau, slot, start_time=None, end_time=None, **dates):
    return services.add_step(
        site,
        actor=bureau,
        label="Gros œuvre",
        start_date=dates.get("start", MONDAY),
        end_date=dates.get("end", FRIDAY),
        team=[],
        slot=slot,
        start_time=start_time,
        end_time=end_time,
    )


def test_a_step_created_without_a_moment_is_a_whole_day(frozen, site, bureau):
    step = make.step(site, bureau, start=MONDAY)
    step.refresh_from_db()
    assert (step.slot, step.start_time, step.end_time) == ("journee", None, None)
    assert step.moment.all_day
    assert _journal("worksite.step_add", step).get().new_value == "Gros œuvre (Le 14.12.2026)"


def test_a_row_inserted_by_the_previous_version_is_a_whole_day(frozen, site, bureau):
    """La version d'avant ignore les colonnes du moment : la base pose « journee » sans heures."""
    model = make.step(site, bureau, start=MONDAY)
    table = Step._meta.db_table
    skipped = {"id", "slot", "start_time", "end_time"}
    columns = [field.column for field in Step._meta.concrete_fields if field.column not in skipped]
    names = ", ".join(connection.ops.quote_name(column) for column in columns)
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {table} ({names}) "  # noqa: S608 (noms tirés du modèle)
            f"SELECT {names} FROM {table} WHERE id = %s RETURNING id",
            [model.pk],
        )
        (new_id,) = cursor.fetchone()
    inserted = Step.objects.get(pk=new_id)
    assert (inserted.slot, inserted.start_time, inserted.end_time) == ("journee", None, None)


def test_the_moment_is_kept_and_journaled_with_the_dates(frozen, site, bureau):
    morning = _with_moment(site, bureau, "matin")
    precise = _with_moment(site, bureau, "heure", time(10), time(15, 30), end=MONDAY)
    morning.refresh_from_db()
    assert morning.moment.when == "Matin"
    assert _journal("worksite.step_add", morning).get().new_value == (
        "Gros œuvre (Du 14.12.2026 au 18.12.2026, le matin)"
    )
    assert _journal("worksite.step_add", precise).get().new_value == (
        "Gros œuvre (Le 14.12.2026, de 10:00 à 15:30)"
    )


@pytest.mark.parametrize(
    ("slot", "times", "field"),
    [
        ("soir", (None, None), "slot"),
        ("heure", (time(10), None), "start_time"),
        ("heure", (time(10), time(9)), "end_time"),
        ("matin", (time(8), None), "start_time"),
    ],
)
def test_a_wrong_moment_is_refused_by_the_rules_of_an_appointment(
    frozen, site, bureau, slot, times, field
):
    with pytest.raises(ValidationError) as refused:
        _with_moment(site, bureau, slot, *times)
    assert field in refused.value.message_dict
    assert not Step.objects.filter(label="Gros œuvre", worksite=site).exists()


def test_the_database_refuses_hours_without_precise_hours(frozen, site, bureau):
    step = make.step(site, bureau, start=MONDAY)
    with pytest.raises(IntegrityError), transaction.atomic():
        Step.objects.filter(pk=step.pk).update(start_time=time(8), end_time=time(9))
    with pytest.raises(IntegrityError), transaction.atomic():
        Step.objects.filter(pk=step.pk).update(slot="heure")
    with pytest.raises(IntegrityError), transaction.atomic():
        Step.objects.filter(pk=step.pk).update(slot="soir")


def test_a_moment_change_is_one_journal_entry_in_words(frozen, site, bureau):
    step = make.step(site, bureau, start=MONDAY, end=FRIDAY)
    changed = services.update_step(step, actor=bureau, slot="matin")
    assert changed == ["Moment"]
    entry = _journal("worksite.step_update", step).get()
    assert (entry.field, entry.old_value, entry.new_value) == (
        "moment",
        "toute la journée",
        "le matin",
    )
    changed = services.update_step(
        step, actor=bureau, slot="heure", start_time=time(10), end_time=time(15, 30)
    )
    assert changed == ["Moment"]
    assert _journal("worksite.step_update", step).order_by("pk").last().new_value == (
        "de 10:00 à 15:30"
    )
    assert (
        services.update_step(
            step, actor=bureau, slot="heure", start_time=time(10), end_time=time(15, 30)
        )
        == []
    )


def test_the_history_says_the_moment_changed(frozen, site, bureau):
    step = make.step(site, bureau, label="Dépose", start=MONDAY, end=FRIDAY)
    services.update_step(step, actor=bureau, slot="apres_midi")
    texts = [line.text for line in sheets.history(site, {step.pk: step})]
    assert "Moment de l'étape « Dépose » modifié : toute la journée → l'après-midi" in texts
