"""Droits des entretiens (D-257, contracts/routes.md) : le bureau seul, contrôlé par le serveur.

Chaque adresse et chaque méthode : 403 pour un technicien, la connexion pour un visiteur, et
jamais rien de changé ; 405 pour un GET sur une action qui modifie.
"""

import pytest
from django.conf import settings
from django.urls import reverse

from apps.maintenance.models import MaintenanceRule, State
from tests import factories

pytestmark = pytest.mark.django_db

# (route, a-t-elle un numéro d'entretien, méthodes acceptées)
ROUTES = [
    ("maintenance:list", False, ("get",)),
    ("maintenance:create", False, ("get", "post")),
    ("maintenance:preview", False, ("get",)),
    ("maintenance:detail", True, ("get",)),
    ("maintenance:edit", True, ("get", "post")),
    ("maintenance:suspend", True, ("post",)),
    ("maintenance:resume", True, ("post",)),
    ("maintenance:stop", True, ("get", "post")),
]
CASES = [(name, has_pk, method) for name, has_pk, methods in ROUTES for method in methods]


def _url(name, has_pk, rule):
    return reverse(name, args=[rule.pk] if has_pk else [])


def _snapshot():
    return list(MaintenanceRule.objects.order_by("pk").values())


@pytest.mark.parametrize(("name", "has_pk", "method"), CASES)
def test_a_technician_gets_403_everywhere(login_client, technicien, rule, name, has_pk, method):
    before = _snapshot()
    data = {"version": rule.version, "subject": "Changé", "every": 1, "unit": "day"}
    response = getattr(login_client(technicien), method)(_url(name, has_pk, rule), data)
    assert response.status_code == 403
    assert _snapshot() == before


@pytest.mark.parametrize(("name", "has_pk", "method"), CASES)
def test_a_visitor_is_sent_to_the_login_page(client, rule, name, has_pk, method):
    before = _snapshot()
    response = getattr(client, method)(_url(name, has_pk, rule), {"version": rule.version})
    assert response.status_code == 302
    assert response["Location"].startswith(reverse(settings.LOGIN_URL))
    assert _snapshot() == before


@pytest.mark.parametrize("who", ["bureau", "direction"])
@pytest.mark.parametrize(("name", "has_pk"), [(n, p) for n, p, m in ROUTES if "get" in m])
def test_the_office_opens_every_page(request, login_client, rule, who, name, has_pk):
    response = login_client(request.getfixturevalue(who)).get(_url(name, has_pk, rule))
    assert response.status_code == 200


@pytest.mark.parametrize("name", ["maintenance:suspend", "maintenance:resume"])
def test_an_action_refuses_get(login_client, bureau, rule, name):
    response = login_client(bureau).get(reverse(name, args=[rule.pk]))
    assert response.status_code == 405
    rule.refresh_from_db()
    assert rule.state == State.ACTIVE


def test_an_unknown_rule_is_404(login_client, bureau):
    office = login_client(bureau)
    for name in ("maintenance:detail", "maintenance:edit", "maintenance:stop"):
        assert office.get(reverse(name, args=[999999])).status_code == 404


def test_an_inactive_field_account_is_refused_too(login_client, make_user, rule):
    worker = make_user("tech.inactif", role="technicien", is_active=False)
    assert login_client(worker).get(reverse("maintenance:list")).status_code in (302, 403)


def test_the_technician_never_sees_the_maintenance_box(login_client, bureau, technicien, rule):
    """Une demande d'entretien confiée au technicien : sa fiche, sans l'encadré du bureau."""
    import datetime

    occurrence = factories.occurrence(rule, datetime.date(2027, 8, 31))
    intervention = occurrence.intervention
    factories.planned(bureau, [technicien], datetime.date(2027, 8, 20), intervention_=intervention)
    page = (
        login_client(technicien)
        .get(reverse("field:detail", args=[intervention.number]))
        .content.decode()
    )
    assert "Entretien périodique" not in page
    assert reverse("maintenance:detail", args=[rule.pk]) not in page
