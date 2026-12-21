"""Politiques d'accès du sous-traitant (spec 018, T011 ; R3, R4, D-303, D-306).

Tant que son accès court : « subcontractor », « worksite » et « authenticated » ouvertes ;
toutes les autres fermées. Accès terminé ou compte désactivé : tout est fermé. Les lignes des
autres rôles sont dans le tableau de tests/accounts/test_models.py.
"""

from datetime import date

import pytest
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.test import RequestFactory

from apps.core.policies import POLICIES, access_policy
from tests import factories

pytestmark = pytest.mark.django_db

OPEN = {"authenticated", "subcontractor", "worksite"}
CLOSED = {"office", "field", "direction", "office_or_field", "inconnue"}


@pytest.mark.parametrize("policy", sorted(OPEN | CLOSED))
def test_a_subcontractor_whose_access_runs_gets_only_his_policies(subcontractor, policy):
    assert subcontractor.allows(policy) is (policy in OPEN)


@pytest.mark.parametrize("policy", sorted(OPEN | CLOSED))
def test_an_ended_access_closes_every_policy(geneva, firm, policy):
    sam = factories.subcontractor(firm, ends_on=date(2026, 12, 31))
    geneva.set(2026, 12, 31, 23, 59)
    assert sam.allows(policy) is (policy in OPEN)
    geneva.set(2027, 1, 1, 0, 0)
    assert sam.allows(policy) is False


@pytest.mark.parametrize("policy", sorted(OPEN))
def test_a_deactivated_subcontractor_is_allowed_nothing(firm, policy):
    sam = factories.subcontractor(firm, is_active=False)
    assert sam.allows(policy) is False


def test_the_new_policies_can_be_declared_on_a_view():
    assert {"worksite", "subcontractor"} <= POLICIES
    for policy in ("worksite", "subcontractor"):
        assert access_policy(policy)(lambda request: HttpResponse()).access_policy == policy


def test_a_view_of_the_office_refuses_a_subcontractor(subcontractor, bureau):
    view = access_policy("office")(lambda request: HttpResponse("bureau"))
    request = RequestFactory().get("/")
    request.user = subcontractor
    with pytest.raises(PermissionDenied):
        view(request)
    request.user = bureau
    assert view(request).status_code == 200


def test_a_view_of_the_worksites_lets_a_subcontractor_and_a_technician_in(
    subcontractor, technicien, bureau
):
    view = access_policy("worksite")(lambda request: HttpResponse("chantier"))
    for user in (subcontractor, technicien, bureau):
        request = RequestFactory().get("/")
        request.user = user
        assert view(request).status_code == 200
