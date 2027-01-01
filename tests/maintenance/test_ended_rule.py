"""Entretien dont la dernière échéance est servie (D-901) : il se corrige sans erreur ni échéance
inventée, et une modification refusée ne laisse rien derrière elle. Données fictives."""

import pytest
from django.urls import reverse

from apps.directory.models import Building
from apps.maintenance import generate, services
from tests import factories

from .test_rhythm_change import NOW, D, _data, _edit, now  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(login_client, bureau):
    return login_client(bureau)


@pytest.fixture
def ending(bureau):
    rule = factories.maintenance_rule(
        bureau,
        every=12,
        first_due=D(2027, 1, 10),
        counts_from=D(2026, 12, 1),
        ends_on=D(2027, 6, 30),
    )
    assert len(generate.run(NOW).created) == 1
    rule.refresh_from_db()
    assert services.next_due(rule) is None
    return rule


def _ended(**changes) -> dict:
    return {"next_due": "", "proposed_due": "", "ends_on": "2027-06-30", **changes}


OPENED_BEFORE = {"next_due": "2027-01-10", "proposed_due": "2027-01-10"}


def test_a_page_opened_before_the_last_request_saves(office, ending):
    response = _edit(office, ending, **_ended(**OPENED_BEFORE, subject="Objet corrigé"))
    ending.refresh_from_db()
    assert (response.status_code, ending.subject) == (302, "Objet corrigé")
    assert ending.first_due == D(2027, 1, 10) and services.next_due(ending) is None


def test_its_preview_opens(office, ending):
    sent = {"entretien": ending.pk, **_data(ending, **_ended(**OPENED_BEFORE))}
    assert office.get(reverse("maintenance:preview"), sent).status_code == 200


def test_its_text_is_corrected_without_a_new_due(office, ending):
    response = _edit(office, ending, **_ended(subject="Objet corrigé"))
    ending.refresh_from_db()
    assert (response.status_code, ending.subject) == (302, "Objet corrigé")


def test_a_new_rhythm_still_needs_a_due(office, ending):
    response = _edit(office, ending, **_ended(every="6"))
    assert "next_due" in response.context["form"].errors


@pytest.mark.parametrize("ends_on", ["", "2030-12-31"])
def test_a_later_end_needs_a_due(office, ending, ends_on):
    """Repartir sans date créerait les échéances passées depuis."""
    response = _edit(office, ending, **_ended(ends_on=ends_on))
    assert "next_due" in response.context["form"].errors
    ending.refresh_from_db()
    assert ending.ends_on == D(2027, 6, 30)


def test_its_end_never_comes_before_its_first_due(office, ending):
    response = _edit(office, ending, **_ended(ends_on="2026-12-31"))
    assert "ends_on" in response.context["form"].errors


def test_a_refused_change_creates_no_address(office, bureau):
    rule = factories.maintenance_rule(bureau, first_due=D(2027, 8, 31))
    before = Building.objects.count()
    response = _edit(
        office,
        rule,
        next_due="2027-08-31",
        proposed_due="2027-08-31",
        every="6",
        version="999",
        location="",
        nouvelle="1",
        street="Rue Neuve",
        number="3",
        postal_code="1000",
        city="Exempleville",
        location_kind="logement",
        floor="2",
    )
    assert services.STALE[:30] in response.content.decode()
    assert Building.objects.count() == before
