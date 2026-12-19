"""Points d'extension de la fiche du terrain pour les apps du dessus (lot F9, spec 017,
contracts/routes.md) : un lien dans le menu des saisies, et l'auditeur du retrait d'une ligne
de matériel par son auteur. Sans app inscrite, la V1 garde exactement ses règles."""

import uuid

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.interventions import corrections, extensions, fieldwork
from apps.interventions.models import MaterialLine
from tests import factories

pytestmark = pytest.mark.django_db


@pytest.fixture
def field(login_client, technicien):
    return login_client(technicien)


@pytest.fixture
def planned(bureau, technicien):
    return factories.planned(bureau, [technicien], timezone.localdate())


def _detail(client, intervention) -> str:
    response = client.get(reverse("field:detail", args=[intervention.number]))
    assert response.status_code == 200
    return response.content.decode()


def _menu(page: str) -> str:
    menu = page[page.index('aria-label="Saisies de l\'intervention"') :]
    return menu[: menu.index("</nav>")]


def _action(request, intervention):
    return [extensions.FieldAction("Action essai", f"/essai/{intervention.number}/", "i-box")]


def _line(intervention, worker) -> MaterialLine:
    fieldwork.add_material(
        intervention, actor=worker, token=uuid.uuid4(), quantity=1, unit="pce", label="Joint"
    )
    return MaterialLine.objects.filter(intervention=intervention).latest("pk")


# Lien du menu « Saisies de l'intervention » ----------------------------------------------


def test_an_app_adds_its_link_right_after_material(field, planned):
    with extensions.use(actions=[_action]):
        menu = _menu(_detail(field, planned))
    assert menu.index(">Matériel<") < menu.index(">Action essai<") < menu.index(">Photos<")
    assert f'class="button secondary i-box" href="/essai/{planned.number}/"' in menu


def test_no_link_without_an_app(field, planned):
    with extensions.use():
        assert "Action essai" not in _detail(field, planned)


@pytest.mark.parametrize("status", ["terminee", "a_poursuivre"])
def test_a_closed_intervention_never_asks_for_links(field, planned, status):
    asked = []

    def maker(request, intervention):
        asked.append(intervention.pk)
        return _action(request, intervention)

    factories.force_status(planned, status)
    with extensions.use(actions=[maker]):
        page = _detail(field, planned)
    assert asked == []
    assert "Action essai" not in page


def test_a_link_costs_no_query_of_its_own(field, planned, django_assert_num_queries):
    with extensions.use():
        _detail(field, planned)  # session et réglages déjà lus
        with CaptureQueriesContext(connection) as without:
            _detail(field, planned)
    with extensions.use(actions=[_action]), django_assert_num_queries(len(without)):
        _detail(field, planned)


# Auditeur du retrait d'une ligne ----------------------------------------------------------


def test_the_listener_hears_a_removal_after_the_line_is_marked(planned, technicien):
    line = _line(planned, technicien)
    heard = []

    def listener(removed, actor):
        removed.refresh_from_db()
        heard.append((removed.pk, removed.removed_by_id, actor.pk))

    with extensions.use(material_listeners=[listener]):
        assert fieldwork.remove_material(planned, line.pk, actor=technicien) is True
        # Déjà retirée : rien ne change, l'auditeur n'est pas rappelé.
        assert fieldwork.remove_material(planned, line.pk, actor=technicien) is False
    assert heard == [(line.pk, technicien.pk, technicien.pk)]


def test_a_listener_that_refuses_keeps_the_line(planned, technicien):
    line = _line(planned, technicien)

    def listener(removed, actor):
        raise ValidationError("Refus d'essai")

    with extensions.use(material_listeners=[listener]), pytest.raises(ValidationError):
        fieldwork.remove_material(planned, line.pk, actor=technicien)
    line.refresh_from_db()
    assert line.removed_at is None


def test_the_office_corrections_never_call_the_listener(planned, technicien, bureau):
    heard = []
    first, second = _line(planned, technicien), _line(planned, technicien)
    with extensions.use(material_listeners=[lambda line, actor: heard.append(line.pk)]):
        planned.refresh_from_db()
        corrections.remove_material(planned, first.pk, actor=bureau, version=planned.version)
        planned.refresh_from_db()
        corrections.correct_material(
            planned,
            second.pk,
            actor=bureau,
            version=planned.version,
            quantity=2,
            unit="pce",
            label="Joint",
        )
    assert heard == []
    assert MaterialLine.objects.filter(pk__in=[first.pk, second.pk], removed_at=None).count() == 0
