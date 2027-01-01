"""Téléphone perdu (lot L6, D-541, TM-111) : fermer les sessions d'un compte, lui donner un mot de
passe provisoire, réinitialiser sa double authentification ou le désactiver retire aussi ses
appareils des notifications : le téléphone perdu ne reçoit plus rien."""

import html

import pytest
from django.test import TestCase

from apps.accounts import devices
from apps.notifications import services
from apps.notifications.models import Device, Kind, Notification
from apps.subcontractors import services as subcontractors
from tests import factories
from tests.conftest import PASSWORD
from tests.notifications.test_push import Phone

pytestmark = pytest.mark.django_db

PROVISIONAL = "Provisoire-Vanne-2026!"
PASSWORDS = {"password1": PROVISIONAL, "password2": PROVISIONAL}
# Les gestes de la Direction sur un compte : adresse, envoi, ce que dit le message.
GESTURES = {
    "fermer-sessions": ({}, "Le compte est déconnecté de tous ses appareils, qui ne reçoivent "),
    "mot-de-passe": (
        PASSWORDS,
        "Mot de passe provisoire enregistré, sessions fermées et appareils retirés des "
        "notifications.",
    ),
    "double-authentification": (
        {},
        "Double authentification réinitialisée, sessions fermées et appareils retirés des "
        "notifications.",
    ),
    "desactiver": (
        {},
        "Compte désactivé : il ne peut plus se connecter et ne reçoit plus de notification.",
    ),
}


def _urgent(worker, intervention, actor):
    """Une notification créée puis validée : l'envoi aux appareils part."""
    with TestCase.captureOnCommitCallbacks(execute=True):
        services.notify(
            [worker], Kind.ASSIGNED, actor=actor, intervention=intervention, facts=" : essai"
        )


@pytest.mark.parametrize("gesture", list(GESTURES))
def test_the_lost_phone_receives_nothing_any_more(
    direction, technicien, technicien_b, login_client, push_service, open_request, gesture
):
    lost, tablet = Phone(technicien, 1), Phone(technicien, 2)
    colleague = Phone(technicien_b, 3)
    _urgent(technicien, open_request, direction)
    assert len(push_service.calls) == 2  # les deux appareils sonnaient bien
    data, message = GESTURES[gesture]
    client = login_client(direction)
    page = client.post(f"/comptes/{technicien.pk}/{gesture}/", data, follow=True)
    assert message in html.unescape(page.content.decode())
    assert not Device.objects.filter(pk__in=[lost.device.pk, tablet.device.pk]).exists()
    assert Device.objects.filter(pk=colleague.device.pk).exists()
    push_service.calls.clear()
    _urgent(technicien, open_request, direction)
    assert push_service.calls == []
    if gesture != "desactiver":  # la cloche reste la référence (FR-002)
        assert Notification.objects.filter(recipient=technicien).count() == 2


@pytest.mark.parametrize("role_fixture", ["bureau", "technicien_b"])
@pytest.mark.parametrize("gesture", list(GESTURES))
def test_nobody_else_removes_the_devices_of_an_account(
    request, technicien, login_client, gesture, role_fixture
):
    phone = Phone(technicien)
    client = login_client(request.getfixturevalue(role_fixture))
    response = client.post(f"/comptes/{technicien.pk}/{gesture}/", GESTURES[gesture][0])
    assert response.status_code == 403
    assert Device.objects.filter(pk=phone.device.pk).exists()


def test_the_pages_say_it_before(direction, technicien, login_client):
    client = login_client(direction)
    page = html.unescape(client.get(f"/comptes/{technicien.pk}/").content.decode())
    assert "Il faudra se reconnecter avec le mot de passe, puis activer de nouveau" in page
    assert "ne pourra plus se connecter, ne recevra plus de notification et sa photo" in page
    page = html.unescape(client.get(f"/comptes/{technicien.pk}/mot-de-passe/").content.decode())
    assert "Tous ses appareils sont déconnectés et ne reçoivent plus de notification" in page
    page = client.get(f"/comptes/{technicien.pk}/double-authentification/").content.decode()
    assert "seront déconnectés, sans plus recevoir de notification" in html.unescape(page)


def test_a_subcontractor_too(bureau, login_client):
    """Le bureau gère ces comptes sur leurs propres pages : même règle, même phrase."""
    person = factories.subcontractor(factories.company(bureau))
    client = login_client(bureau)
    for gesture, data in (("mot-de-passe", PASSWORDS), ("double-authentification", {})):
        phone = Phone(person)
        page = client.post(f"/chantiers/sous-traitants/{person.pk}/{gesture}/", data, follow=True)
        assert "ses appareils retirés des notifications" in html.unescape(page.content.decode())
        assert not Device.objects.filter(pk=phone.device.pk).exists()
    phone = Phone(person)
    subcontractors.end_access(person, actor=bureau)
    assert not Device.objects.filter(pk=phone.device.pk).exists()


def test_a_new_office_role_keeps_the_notifications(direction, technicien, login_client):
    """Un rôle du bureau ferme les sessions (D-551), mais la personne a toujours son téléphone."""
    phone = Phone(technicien)
    data = {"first_name": "Tom", "last_name": "Terrain", "role": "bureau"}
    page = login_client(direction).post(f"/comptes/{technicien.pk}/", data, follow=True)
    assert "Compte enregistré et sessions fermées." in html.unescape(page.content.decode())
    assert Device.objects.filter(pk=phone.device.pk).exists()


def test_one_registry_for_the_devices(technicien, technicien_b):
    """Les comptes n'importent pas les notifications (tests/test_boundaries.py) : elles
    s'inscrivent au démarrage, et le nombre retiré revient."""
    Phone(technicien, 1), Phone(technicien, 2), Phone(technicien_b, 3)
    assert devices.forget(technicien) == 2
    assert devices.forget(technicien) == 0
    with devices.use():
        assert devices.forget(technicien_b) == 0
    assert Device.objects.count() == 1


NEW_PASSWORD = "Nouveau-Siphon-2027!"
CHANGE = {"old_password": PASSWORD, "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD}
BOX = "Retirer aussi mes appareils des notifications"


@pytest.mark.parametrize("asked", [False, True])
def test_changing_my_password_removes_my_devices_only_if_asked(
    technicien, technicien_b, login_client, asked
):
    """D-884 : la case, décochée au départ ; les appareils des autres ne bougent pas."""
    mine, other = Phone(technicien, 1), Phone(technicien_b, 2)
    client = login_client(technicien)
    page = client.get("/mot-de-passe/")
    assert BOX in page.content.decode()
    assert not page.context["form"]["forget_devices"].value()
    data = CHANGE | ({"forget_devices": "on"} if asked else {})
    said = html.unescape(client.post("/mot-de-passe/", data, follow=True).content.decode())
    assert ("Vos appareils ne reçoivent plus de notification." in said) is asked
    technicien.refresh_from_db()
    assert technicien.check_password(NEW_PASSWORD)
    assert Device.objects.filter(pk=mine.device.pk).exists() is not asked
    assert Device.objects.filter(pk=other.device.pk).exists()


def test_a_refused_password_change_keeps_the_devices(technicien, login_client):
    phone = Phone(technicien)
    data = CHANGE | {"old_password": "Mauvais-Siphon-2027!", "forget_devices": "on"}
    assert login_client(technicien).post("/mot-de-passe/", data).status_code == 200
    assert Device.objects.filter(pk=phone.device.pk).exists()


def test_without_a_device_the_box_is_not_shown(technicien, login_client):
    assert BOX not in login_client(technicien).get("/mot-de-passe/").content.decode()
