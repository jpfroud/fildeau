"""Étapes (FR-005, FR-012, FR-013) : ajout, modification, retrait doux, fin et réouverture,
chacune au journal ; deux fins simultanées n'en font qu'une."""

import threading
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction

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
