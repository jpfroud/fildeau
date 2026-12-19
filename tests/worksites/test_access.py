"""Qui voit un chantier et qui peut y faire quoi (D-221, research.md R3)."""

import pytest
from django.utils import timezone

from apps.worksites import access, services
from apps.worksites.models import Document, DocumentKind
from tests.worksites import make

pytestmark = pytest.mark.django_db


@pytest.fixture
def site(bureau):
    return make.worksite(bureau)


def _visible(user, site) -> bool:
    return access.worksites_visible_to(user).filter(pk=site.pk).exists()


def test_office_sees_every_worksite(site, bureau, direction):
    assert _visible(bureau, site) and _visible(direction, site)


def test_field_worker_sees_only_his_worksites(site, bureau, technicien, make_user):
    assert not _visible(technicien, site)
    site.team.add(technicien)
    assert _visible(technicien, site)
    site.team.clear()
    other = make_user("tech.c", role="technicien")
    step = make.step(site, bureau, team=[technicien])
    assert _visible(technicien, site) and not _visible(other, site)
    services.remove_step(step, actor=bureau)
    assert not _visible(technicien, site)  # équipe d'une étape retirée
    site.manager = other
    site.save()
    assert _visible(other, site)


def test_cancelled_worksite_disappears_from_the_field(site, bureau, technicien):
    site.team.add(technicien)
    services.cancel(site, actor=bureau)
    assert not _visible(technicien, site)
    assert _visible(bureau, site)


def test_inactive_or_non_field_accounts_see_nothing(site, technicien, make_user):
    site.team.add(technicien)
    technicien.is_active = False
    technicien.save()
    assert not _visible(technicien, site)
    stopped = make_user("tech.stop", role="technicien", is_field_worker=False)
    site.team.add(stopped)
    assert not _visible(stopped, site)


def test_who_may_finish_a_step(site, bureau, direction, technicien, technicien_b, make_user):
    step = make.step(site, bureau, team=[technicien])
    site.team.add(technicien_b)
    assert access.can_act_on_step(bureau, step)
    assert access.can_act_on_step(direction, step)
    assert access.can_act_on_step(technicien, step)
    assert not access.can_act_on_step(technicien_b, step)  # voit le chantier, pas son étape
    manager = make_user("tech.chef", role="technicien")
    site.manager = manager
    site.save()
    step.refresh_from_db()
    assert access.can_act_on_step(manager, step)


def test_who_may_remove_a_photo_or_an_observation(site, bureau, technicien, technicien_b):
    site.team.add(technicien, technicien_b)
    photo = make.photo(site, technicien)
    assert access.can_remove(technicien, photo)
    assert access.can_remove(bureau, photo)
    assert not access.can_remove(technicien_b, photo)


def test_field_documents_hide_priced_and_unshared(site, bureau, technicien):
    common = {
        "worksite": site,
        "kind": DocumentKind.DOCUMENT,
        "file": "chantiers/documents/x.pdf",
        "content_type": "application/pdf",
        "size": 10,
        "uploaded_by": bureau,
    }
    shown = Document.objects.create(original_name="plan.pdf", team_visible=True, **common)
    Document.objects.create(original_name="devis.pdf", has_prices=True, **common)
    Document.objects.create(original_name="interne.pdf", **common)
    removed = Document.objects.create(
        original_name="ancien.pdf",
        team_visible=True,
        removed_at=timezone.now(),
        removed_by=bureau,
        **common,
    )
    assert list(access.field_documents(technicien, site)) == [shown]
    assert removed not in access.field_documents(bureau, site)
    assert access.field_documents(bureau, site).count() == 3
