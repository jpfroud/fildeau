"""Contraintes des tables de bexio (data-model.md) : la base refuse les lignes incohérentes."""

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.bexio.models import Connection, ContactLink, Draft, DraftState
from tests import factories

pytestmark = pytest.mark.django_db


def connection(**extra):
    values = {
        "state": "connected",
        "company_id": 7,
        "bexio_user_id": 3,
        "connected_at": timezone.now(),
    }
    return Connection.objects.create(**(values | extra))


def draft(actor, *, intervention=None, worksite=None, state=DraftState.DRAFT, **extra):
    number = Draft.objects.count() + 1
    return Draft.objects.create(
        intervention=intervention,
        worksite=worksite,
        api_reference=extra.pop("api_reference", f"fildeau-essai-{number}"),
        company_id=7,
        state=state,
        prepared_by=actor,
        prepared_at=timezone.now(),
        **extra,
    )


def refused(make):
    with pytest.raises(IntegrityError), transaction.atomic():
        make()


def test_a_single_connection_row(direction):
    connection(connected_by=direction)
    refused(lambda: connection(connected_by=direction))
    refused(lambda: Connection.objects.update(state="autre"))


def test_one_contact_link_per_requester(bureau):
    requester = factories.requester()
    ContactLink.objects.create(
        requester=requester, company_id=7, contact_id=11, linked_by=bureau, linked_at=timezone.now()
    )
    refused(
        lambda: ContactLink.objects.create(
            requester=requester,
            company_id=7,
            contact_id=12,
            linked_by=bureau,
            linked_at=timezone.now(),
        )
    )


def test_a_draft_names_exactly_one_object(bureau):
    item = factories.intervention(bureau)
    refused(lambda: draft(bureau))
    from tests.worksites import make

    site = make.worksite(bureau)
    refused(lambda: draft(bureau, intervention=item, worksite=site))
    assert draft(bureau, intervention=item).pk
    assert draft(bureau, worksite=site).pk


def test_one_open_draft_per_object_but_closed_ones_stay(bureau):
    item = factories.intervention(bureau)
    first = draft(bureau, intervention=item)
    refused(lambda: draft(bureau, intervention=item, state=DraftState.PENDING))
    first.state = DraftState.CANCELLED
    first.save()
    second = draft(bureau, intervention=item, attempt=2)
    assert second.attempt == 2
    refused(lambda: draft(bureau, intervention=item, state=DraftState.INVOICED, attempt=3))


def test_api_reference_is_unique_and_attempt_starts_at_one(bureau):
    item = factories.intervention(bureau)
    other = factories.intervention(bureau)
    draft(bureau, intervention=item, api_reference="fildeau-i1-1")
    refused(lambda: draft(bureau, intervention=other, api_reference="fildeau-i1-1"))
    refused(lambda: draft(bureau, intervention=other, attempt=0))
