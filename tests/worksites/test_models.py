"""Modèles des chantiers (data-model.md) : chaque contrainte refuse sa valeur interdite ;
dates, avancement et retard tirés des étapes actives (``with_progress``)."""

from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.worksites import services
from apps.worksites.models import Document, DocumentKind, Observation, Photo, Step, Worksite
from tests.worksites import make

pytestmark = pytest.mark.django_db


def _refused(update, **values):
    with pytest.raises(IntegrityError), transaction.atomic():
        update.update(**values)


@pytest.fixture
def site(bureau):
    return make.worksite(bureau)


def test_worksite_constraints_refuse_forbidden_values(site, bureau):
    rows = Worksite.objects.filter(pk=site.pk)
    _refused(rows, number="2026-001")
    _refused(rows, quote_amount=-1)
    _refused(rows, cancelled_at=timezone.now())  # sans auteur
    _refused(rows, invoice_reference="F-1")  # sans date ni auteur
    _refused(
        rows,
        cancelled_at=timezone.now(),
        cancelled_by=bureau,
        invoice_reference="F-1",
        invoiced_at=timezone.now(),
        invoiced_by=bureau,
    )


def test_step_constraints_refuse_forbidden_values(site, bureau):
    step = make.step(site, bureau)
    rows = Step.objects.filter(pk=step.pk)
    _refused(rows, end_date=step.start_date - timedelta(days=1))
    _refused(rows, done_at=timezone.now())  # sans auteur
    _refused(rows, removed_at=timezone.now())  # sans auteur
    _refused(
        rows,
        done_at=timezone.now(),
        done_by=bureau,
        removed_at=timezone.now(),
        removed_by=bureau,
    )


def test_observation_photo_and_document_constraints(site, bureau):
    observation = Observation.objects.create(worksite=site, text="Fuite au sous-sol", author=bureau)
    _refused(Observation.objects.filter(pk=observation.pk), text="")
    _refused(Observation.objects.filter(pk=observation.pk), removed_at=timezone.now())
    photo = make.photo(site, bureau)
    _refused(Photo.objects.filter(pk=photo.pk), size=0)
    document = Document.objects.create(
        worksite=site,
        kind=DocumentKind.PLAN,
        file="chantiers/documents/plan.pdf",
        original_name="plan.pdf",
        content_type="application/pdf",
        size=10,
        uploaded_by=bureau,
    )
    rows = Document.objects.filter(pk=document.pk)
    _refused(rows, has_prices=True, team_visible=True)
    _refused(rows, kind="devis")
    _refused(rows, content_type="text/html")
    _refused(rows, size=0)


def _progress(site, today):
    return Worksite.objects.with_progress(today).get(pk=site.pk)


def test_progress_without_step(site):
    row = _progress(site, make.today())
    assert (row.steps_total, row.steps_done, row.steps_late) == (0, 0, 0)
    assert row.first_day is None and row.last_day is None and row.next_end is None


def test_progress_counts_active_steps_only(site, bureau):
    today = make.today()
    first = make.step(
        site, bureau, label="Dépose", start=today - timedelta(days=9), end=today - timedelta(days=5)
    )
    late = make.step(
        site,
        bureau,
        label="Colonnes",
        start=today - timedelta(days=4),
        end=today - timedelta(days=1),
    )
    make.step(
        site,
        bureau,
        label="Finitions",
        start=today + timedelta(days=2),
        end=today + timedelta(days=6),
    )
    removed = make.step(site, bureau, label="Retirée", start=today + timedelta(days=30))
    make.finish(first, bureau)
    services.remove_step(removed, actor=bureau)
    row = _progress(site, today)
    assert (row.steps_total, row.steps_done, row.steps_late) == (3, 1, 1)
    assert row.first_day == first.start_date
    assert row.last_day == today + timedelta(days=6)
    assert row.next_end == late.end_date


def test_one_step(site, bureau):
    today = make.today()
    make.step(site, bureau, start=today, end=today)
    row = _progress(site, today)
    assert (row.steps_total, row.steps_done, row.steps_late) == (1, 0, 0)
    assert row.first_day == row.last_day == row.next_end == today
