"""Ce qui a changé pendant la saisie se dit, même à côté d'une autre erreur (D-891)."""

import uuid
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.stock import services
from apps.stock.models import Article
from tests import factories
from tests.seen import opened

pytestmark = pytest.mark.django_db


def _take(**extra):
    return {"token": str(uuid.uuid4()), "unit": "m", "quantity": "5"} | extra


def test_a_changed_unit_is_said_beside_another_error(login_client, bureau, technicien):
    item = factories.article(bureau, name="Tube essai", unit="m", quantity="40")
    Article.objects.filter(pk=item.pk).update(unit="rouleau")
    page = login_client(technicien).post(reverse("stock:take"), _take(article=item.pk))
    form = page.context["form"]
    assert form.errors["quantity"] == [services.UNIT_CHANGED] and "pour" in form.errors
    assert form["unit"].value() == "rouleau"


def test_a_take_during_another_refusal_is_not_erased(login_client, bureau, technicien):
    family = factories.family(bureau, name="Tubes essai")
    item = factories.article(bureau, family, name="Tube A", unit="m", quantity="4")
    factories.article(bureau, family, name="Tube B", unit="m", quantity="1")
    office, url = login_client(bureau), reverse("stock:article_edit", args=[item.pk])
    data = opened(office, url) | {
        "name": "Tube B",
        "unit": "rouleau",
        "stock": "2",
        "counted_in": "rouleau",
        "last_movement": services.last_movement(item),
    }
    login_client(technicien).post(
        reverse("stock:take"), _take(article=item.pk, quantity="1", pour="rien")
    )
    form = office.post(url, data).context["form"]
    again = {name: form[name].value() for name in form.fields if form[name].value()}
    page = office.post(url, again | {"name": "Tube A bis"})
    item.refresh_from_db()
    assert page.status_code == 200 and (item.unit, item.quantity) == ("m", Decimal("3"))


def test_an_altered_address_breaks_nothing(login_client, bureau, technicien):
    item = factories.article(bureau, name="Joint essai")
    results = login_client(technicien).get(
        reverse("stock:take"),
        {"q": "introuvable", "intervention": "abc"},
        HTTP_HX_REQUEST="true",
        HTTP_HX_TARGET="take-results",
    )
    assert results.status_code == 200
    page = login_client(bureau).get(reverse("stock:index"), {"famille": "abc"})
    assert page.status_code == 200 and item.name in page.content.decode()


def test_euros_are_money():
    assert services.has_money("vanne 12 euros") and services.has_money("1 euro")
    assert not services.has_money("Mitigeur Eurostyle")
