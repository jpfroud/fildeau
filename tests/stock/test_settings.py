"""Paramètres › Dépôt (spec 017, US3, T024 ; FR-023, D-293) : « Prévenir la Direction à chaque
prise », activé par défaut, réservé à la Direction, noté au journal. Données fictives."""

import pytest
from django.urls import reverse

from apps.core.models import AuditEntry
from apps.stock import services
from apps.stock.models import StockSettings

pytestmark = pytest.mark.django_db

URL = reverse("stock:settings")


def test_on_by_default():
    assert StockSettings.load().notify_each_take is True


@pytest.mark.parametrize("method", ["get", "post"])
@pytest.mark.parametrize("who", ["technicien", "bureau", "office_field"])
def test_only_the_direction_opens_it(login_client, request, who, method):
    user = request.getfixturevalue(who)
    response = getattr(login_client(user), method)(URL, {"notify_each_take": ""})
    assert response.status_code == 403
    assert StockSettings.load().notify_each_take is True


def test_a_visitor_is_sent_to_the_login(client):
    response = client.get(URL)
    assert response.status_code == 302 and reverse("accounts:login") in response["Location"]


def test_the_direction_turns_it_off_then_on_with_the_journal(login_client, direction):
    browser = login_client(direction)
    page = browser.get(URL).content.decode()
    assert "Prévenir la Direction à chaque prise" in page and "checked" in page
    response = browser.post(URL, {})
    assert response.status_code == 302 and response["Location"] == URL
    assert StockSettings.load().notify_each_take is False
    browser.post(URL, {"notify_each_take": "on"})
    assert StockSettings.load().notify_each_take is True
    entries = AuditEntry.objects.filter(action="stock.settings.update").order_by("pk")
    assert [(entry.old_value, entry.new_value) for entry in entries] == [
        ("oui", "non"),
        ("non", "oui"),
    ]
    assert {entry.actor_id for entry in entries} == {direction.pk}


def test_saving_without_change_writes_nothing(direction):
    assert services.update_settings(actor=direction, notify_each_take=True) is False
    assert not AuditEntry.objects.filter(action="stock.settings.update").exists()
    assert StockSettings.load().updated_by is None


def test_the_page_says_who_changed_it(login_client, direction):
    services.update_settings(actor=direction, notify_each_take=False)
    page = login_client(direction).get(URL).content.decode()
    assert "Modifié le" in page
    # Le nom entier et un seul point (R57-11) : « par Dana D.. » se lisait avant.
    assert f"par {direction.display_name}.</p>" in page
