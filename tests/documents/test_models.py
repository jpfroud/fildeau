"""Modèle des documents de la rubrique (lot F8 ; data-model.md, D-280, D-286, D-289).

Les contraintes de la base sont le dernier rempart : le service et le formulaire refusent les
mêmes cas avec un message clair (tests/documents/test_services.py).
"""

import importlib

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.uploads import MEGABYTE
from apps.documents.models import Document, Nature, Target
from tests import factories

pytestmark = pytest.mark.django_db


def _refused(constraint, actor, **fields):
    with (
        pytest.raises(IntegrityError, match=f"documents_document_{constraint}"),
        transaction.atomic(),
    ):
        factories.document(actor, **fields)


def test_a_document_is_attached_to_one_target_at_most(bureau):
    building = factories.building()
    location = factories.location(building)
    intervention = factories.intervention(bureau)
    _refused("one_target", bureau, building=building, location=location)
    _refused("one_target", bureau, building=building, intervention=intervention)
    _refused("one_target", bureau, location=location, intervention=intervention)
    for target in ({"building": building}, {"location": location}, {"intervention": intervention}):
        assert factories.document(bureau, **target).target_kind != Target.COMPANY
    assert factories.document(bureau).target_kind == Target.COMPANY


def test_a_document_with_prices_is_never_shown_to_the_team(bureau):
    _refused("prices_never_shown", bureau, has_prices=True, team_visible=True)
    assert factories.document(bureau, has_prices=True).has_prices
    assert factories.document(bureau, team_visible=True).team_visible


def test_only_the_types_of_the_table_are_stored(bureau):
    _refused("content_type_valid", bureau, content_type="image/gif")
    _refused("content_type_valid", bureau, content_type="text/html")
    assert factories.document(bureau, content_type="video/quicktime", name="v.mov").is_video


@pytest.mark.parametrize(
    ("content_type", "size", "allowed"),
    [
        ("application/pdf", 20 * MEGABYTE, True),
        ("application/pdf", 20 * MEGABYTE + 1, False),
        ("image/jpeg", 20 * MEGABYTE + 1, False),
        ("video/mp4", 50 * MEGABYTE, True),
        ("video/mp4", 50 * MEGABYTE + 1, False),
        ("video/quicktime", 21 * MEGABYTE, True),
        ("application/pdf", 0, False),
    ],
)
def test_the_size_limit_depends_on_the_type(bureau, content_type, size, allowed):
    if allowed:
        assert factories.document(bureau, content_type=content_type, size=size).size == size
    else:
        _refused("size_valid", bureau, content_type=content_type, size=size)


def test_a_video_is_never_a_plan(bureau):
    _refused("plan_not_video", bureau, is_plan=True, content_type="video/mp4")
    assert factories.document(bureau, is_plan=True).nature == Nature.PLAN
    assert factories.document(bureau, is_plan=True, content_type="image/png").nature == Nature.PLAN


@pytest.mark.parametrize("label", ["   ", " Plan", "Plan ", "Plan\nB", "Plan\r"])
def test_a_label_has_no_lone_space_nor_line_break(bureau, label):
    _refused("label_valid", bureau, label=label)


def test_a_label_may_be_empty_or_plain(bureau):
    assert factories.document(bureau, label="").title == "note-fictive.pdf"
    assert factories.document(bureau, label="Plan du 2e étage").title == "Plan du 2e étage"


def test_a_removal_names_its_author(bureau):
    _refused("removal_complete", bureau, removed_at=timezone.now())
    _refused("removal_complete", bureau, removed_by=bureau)
    removed = factories.document(bureau, removed_at=timezone.now(), removed_by=bureau)
    assert removed.is_removed
    assert not factories.document(bureau).is_removed


@pytest.mark.parametrize(
    ("content_type", "is_plan", "nature"),
    [
        ("video/mp4", False, Nature.VIDEO),
        ("video/quicktime", False, Nature.VIDEO),
        ("application/pdf", True, Nature.PLAN),
        ("image/webp", True, Nature.PLAN),
        ("image/jpeg", False, Nature.PHOTO),
        ("application/pdf", False, Nature.DOCUMENT),
    ],
)
def test_the_nature_comes_from_the_type_and_the_plan_box(bureau, content_type, is_plan, nature):
    document = factories.document(bureau, content_type=content_type, is_plan=is_plan)
    assert document.nature == nature


def test_the_target_is_the_attached_object(bureau):
    building = factories.building()
    location = factories.location(building)
    intervention = factories.intervention(bureau)
    cases = [
        ({}, Target.COMPANY, None),
        ({"building": building}, Target.BUILDING, building),
        ({"location": location}, Target.LOCATION, location),
        ({"intervention": intervention}, Target.INTERVENTION, intervention),
    ]
    for fields, kind, target in cases:
        document = factories.document(bureau, **fields)
        assert (document.target_kind, document.target) == (kind, target)


def test_new_documents_come_first_and_are_office_only(bureau):
    first = factories.document(bureau)
    second = factories.document(bureau)
    assert list(Document.objects.all()) == [second, first]
    assert not first.team_visible and not first.has_prices and not first.is_plan
    assert str(first) == "note-fictive.pdf"


def test_the_first_migration_does_not_depend_on_worksites():
    """D-289 : aucune clé vers les chantiers ; la rubrique s'installe sans F5."""
    migration = importlib.import_module("apps.documents.migrations.0001_initial").Migration
    assert all(app != "worksites" for app, _ in migration.dependencies)
