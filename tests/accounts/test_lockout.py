"""Blocage de la connexion : combien de temps, jusqu'à quelle heure, et qui débloque (recette
R58-1 et R58-2, D-712 et D-713).

L'horloge est figée, celle de django-axes comprise : cinq mots de passe faux à 11 h 34, puis ce que
la personne vit. Seuils réels, sauf là où un essai les réduit. Données fictives ; adresses des
plages réservées à la documentation (RFC 5737).
"""

import html
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from axes.models import AccessAttempt
from django.contrib.auth.backends import ModelBackend
from django.test import Client
from django.utils import timezone

from apps.core.models import AuditEntry
from config import settings as project_settings
from tests import factories
from tests.accounts.test_account_management import PROVISIONAL
from tests.conftest import ORIGIN, PASSWORD, post_login

pytestmark = pytest.mark.django_db

WRONG = "mauvais-mot-de-passe"
UNKNOWN = "personne.inconnue"
ELSEWHERE = "198.51.100.60"


class Clock:
    """Heure suisse, la même pour Django et pour django-axes, avancée à la main."""

    def __init__(self, monkeypatch):
        self.value = datetime(2026, 12, 22, 11, 34, 20, tzinfo=ZoneInfo("Europe/Zurich"))
        monkeypatch.setattr(timezone, "now", lambda: self.value)
        for place in ("axes.handlers.proxy.now", "axes.attempts.now"):
            monkeypatch.setattr(place, lambda: self.value)

    def advance(self, **delta) -> None:
        self.value += timedelta(**delta)


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


@pytest.fixture
def firm(bureau):
    return factories.company(bureau)


def _wrong(username, times=project_settings.AXES_FAILURE_LIMIT, origin=ORIGIN):
    for _ in range(times):
        response = post_login(Client(), username, WRONG, origin=origin)
    return response


def _pair(username):
    """Un compte depuis une adresse (django-axes)."""
    _wrong(username)


def _account(username):
    """Un compte, depuis plusieurs adresses, sans que l'une d'elles soit bloquée."""
    for number in range(3):
        _wrong(username, times=4, origin=f"203.0.113.{20 + number}")


def _address(username):
    """Une adresse, sur plusieurs comptes dont aucun n'est bloqué."""
    for number in range(8):
        _wrong(f"inconnu.{number}", times=4)


LIMITS = pytest.mark.parametrize("reach", [_pair, _account, _address])


def _page(response) -> str:
    return html.unescape(response.content.decode()).replace("\u00a0", " ")


# --- Combien de temps (R58-1) ------------------------------------------------------------


@LIMITS
def test_an_attempt_during_the_block_does_not_extend_it(clock, technicien, reach):
    """Bloquée à 11 h 34, la personne réessaie chaque minute : elle entre à 11 h 50 quand même."""
    reach("technicien.test")
    for _ in range(14):
        clock.advance(minutes=1)
        assert post_login(Client(), "technicien.test", PASSWORD).status_code == 429
    clock.advance(seconds=59)
    assert post_login(Client(), "technicien.test", PASSWORD).status_code == 429
    clock.advance(seconds=2)
    assert post_login(Client(), "technicien.test", PASSWORD).status_code == 302


@LIMITS
def test_the_block_ends_alike_for_an_account_that_does_not_exist(clock, reach):
    reach(UNKNOWN)
    clock.advance(minutes=10)
    assert post_login(Client(), UNKNOWN, WRONG).status_code == 429
    clock.advance(minutes=5, seconds=1)
    assert post_login(Client(), UNKNOWN, WRONG).status_code == 200


@LIMITS
def test_nothing_is_checked_during_the_block(clock, technicien, reach, monkeypatch):
    """Ni mot de passe examiné, ni échec de plus : quelqu'un qui devine n'apprend rien."""
    reach("technicien.test")
    counted = list(AccessAttempt.objects.order_by("pk").values())
    checked = []
    monkeypatch.setattr(
        ModelBackend, "authenticate", lambda self, request, **credentials: checked.append(1)
    )
    for password in (PASSWORD, WRONG):
        clock.advance(minutes=1)
        assert post_login(Client(), "technicien.test", password).status_code == 429
    assert checked == []
    assert list(AccessAttempt.objects.order_by("pk").values()) == counted


@LIMITS
def test_every_attempt_during_the_block_is_in_the_log(clock, technicien, reach):
    reach("technicien.test")
    failed = AuditEntry.objects.filter(action="auth.login_failed", object_id=technicien.pk)
    locked = AuditEntry.objects.filter(action="auth.lockout", object_id=technicien.pk)
    before = failed.count(), locked.count()
    clock.advance(minutes=1)
    post_login(Client(), "technicien.test", PASSWORD)
    assert (failed.count(), locked.count()) == (before[0] + 1, before[1] + 1)


def test_after_the_block_five_attempts_are_free_again(clock, technicien):
    """Les seuils restent : cinq essais, puis quinze minutes, autant de fois qu'il faut."""
    _pair("technicien.test")
    clock.advance(minutes=15, seconds=1)
    assert _wrong("technicien.test", times=4).status_code == 200
    assert _wrong("technicien.test", times=1).status_code == 429
    clock.advance(minutes=14)
    assert post_login(Client(), "technicien.test", PASSWORD).status_code == 429


# --- Un nouveau mot de passe débloque (R58-1) --------------------------------------------


def _reset(client, path):
    data = {"password1": PROVISIONAL, "password2": PROVISIONAL}
    assert client.post(path, data).status_code == 302


@pytest.mark.parametrize("reach", [_pair, _account])
def test_a_password_given_by_the_direction_lets_the_person_in_at_once(
    clock, direction, technicien, login_client, reach
):
    reach("technicien.test")
    assert post_login(Client(), "technicien.test", PASSWORD).status_code == 429
    _reset(login_client(direction), f"/comptes/{technicien.pk}/mot-de-passe/")
    assert post_login(Client(), "technicien.test", PROVISIONAL).status_code == 302


@pytest.mark.parametrize("reach", [_pair, _account])
def test_a_password_given_by_the_office_lets_the_subcontractor_in_at_once(
    clock, bureau, firm, login_client, reach
):
    person = factories.subcontractor(firm, password=PASSWORD)
    reach(person.username)
    _reset(login_client(bureau), f"/chantiers/sous-traitants/{person.pk}/mot-de-passe/")
    assert post_login(Client(), person.username, PROVISIONAL).status_code == 302


def test_a_new_password_unblocks_only_this_account(
    clock, direction, technicien, bureau, login_client
):
    """Un autre compte bloqué et un compte qui n'existe pas le restent, à la même adresse."""
    for username in ("technicien.test", "bureau.test", UNKNOWN):
        _pair(username)
    _reset(login_client(direction), f"/comptes/{technicien.pk}/mot-de-passe/")
    other = post_login(Client(), "bureau.test", PASSWORD)
    unknown = post_login(Client(), UNKNOWN, PASSWORD)
    assert (other.status_code, unknown.status_code) == (429, 429)
    assert _page(other) == _page(unknown)


def test_a_new_password_does_not_free_an_address_that_tries_other_accounts(
    clock, direction, technicien, login_client
):
    """La limite par adresse garde les échecs des autres comptes : la réinitialisation ne sert pas
    à continuer une série d'essais."""
    _address("technicien.test")
    _reset(login_client(direction), f"/comptes/{technicien.pk}/mot-de-passe/")
    assert post_login(Client(), "technicien.test", PROVISIONAL).status_code == 429
    elsewhere = post_login(Client(), "technicien.test", PROVISIONAL, origin=ELSEWHERE)
    assert elsewhere.status_code == 302


def test_a_refused_password_does_not_unblock(clock, direction, technicien, login_client):
    _pair("technicien.test")
    path = f"/comptes/{technicien.pk}/mot-de-passe/"
    response = login_client(direction).post(path, {"password1": "court", "password2": "court"})
    assert response.status_code == 200
    assert post_login(Client(), "technicien.test", PASSWORD).status_code == 429


# --- Jusqu'à quelle heure (R58-2) --------------------------------------------------------


def test_the_page_says_when_the_block_ends_and_leads_back(clock, technicien):
    """À la minute suivante : à l'heure dite, l'essai passe."""
    page = _page(_wrong("technicien.test"))
    assert "Connexion bloquée" in page
    assert "bloquée 15 minutes, jusqu'à 11:50." in page
    assert '<a class="button cta" href="/connexion/">Revenir à la connexion</a>' in page
    clock.advance(minutes=10)
    assert "jusqu'à 11:50." in _page(post_login(Client(), "technicien.test", PASSWORD))
    clock.value = clock.value.replace(hour=11, minute=50, second=0)
    assert post_login(Client(), "technicien.test", PASSWORD).status_code == 302


def test_an_end_on_the_minute_is_not_pushed_to_the_next_one(clock, technicien):
    clock.value = clock.value.replace(second=0)
    assert "jusqu'à 11:49." in _page(_wrong("technicien.test"))


@LIMITS
def test_the_end_is_told_whatever_limit_is_reached(clock, technicien, reach):
    reach("technicien.test")
    response = post_login(Client(), "technicien.test", PASSWORD)
    assert response.status_code == 429
    assert "jusqu'à 11:50" in _page(response)


def test_the_end_is_the_latest_of_the_limits_reached(clock, technicien):
    """Bloqué ici depuis 11 h 34, et le compte partout depuis 11 h 40 (échecs d'appareils connus,
    que la limite du compte ne refuse pas) : l'heure dite est celle où un essai d'ici passe."""
    _pair("technicien.test")
    clock.advance(minutes=6)
    AccessAttempt.objects.create(
        username="technicien.test", ip_address=ELSEWHERE, failures_since_start=10
    )
    assert "jusqu'à 11:56" in _page(post_login(Client(), "technicien.test", PASSWORD))
    clock.value = clock.value.replace(hour=11, minute=56, second=0)
    assert post_login(Client(), "technicien.test", PASSWORD).status_code == 302


def test_the_end_moves_with_the_oldest_failures(clock, technicien, settings):
    """Échecs répartis : le compte se débloque quand assez d'entre eux ont plus de 15 minutes, pas
    15 minutes après le dernier."""
    settings.LOGIN_FAILURES_PER_ACCOUNT = 3
    for number in range(3):
        _wrong("technicien.test", times=1, origin=f"203.0.113.{20 + number}")
        clock.advance(minutes=2)
    response = post_login(Client(), "technicien.test", PASSWORD, origin=ELSEWHERE)
    assert "jusqu'à 11:50" in _page(response)
    clock.value = clock.value.replace(minute=50, second=0)
    response = post_login(Client(), "technicien.test", PASSWORD, origin=ELSEWHERE)
    assert response.status_code == 302


TOKEN = re.compile(r'name="csrfmiddlewaretoken" value="[^"]+"')


@LIMITS
def test_the_same_page_for_an_account_that_does_not_exist(clock, technicien, reach):
    """Ni le texte ni l'heure ne disent si le compte existe."""
    reach("technicien.test")
    existing = post_login(Client(), "technicien.test", WRONG)
    AccessAttempt.objects.all().delete()
    reach(UNKNOWN)
    unknown = post_login(Client(), UNKNOWN, WRONG)
    assert (existing.status_code, unknown.status_code) == (429, 429)
    pages = [TOKEN.sub("", _page(response)) for response in (existing, unknown)]
    assert pages[0].replace("technicien.test", UNKNOWN) == pages[1]


# --- « Compte et accès » : voir et débloquer (R58-2) -------------------------------------

BLOCKED = "Connexion bloquée jusqu'à 11:50"
UNBLOCK = ">Débloquer</button>"


@pytest.mark.parametrize("reach", [_pair, _account])
def test_the_direction_sees_the_block_and_ends_it(
    clock, direction, technicien, login_client, reach
):
    client, path = login_client(direction), f"/comptes/{technicien.pk}/"
    assert "Débloquer" not in _page(client.get(path))
    reach("technicien.test")
    page = _page(client.get(path))
    assert BLOCKED in page and UNBLOCK in page
    page = _page(client.post(f"{path}debloquer/", follow=True))
    assert "Connexion débloquée" in page
    assert BLOCKED not in page and UNBLOCK not in page
    entry = AuditEntry.objects.get(action="account.unlock")
    assert (entry.actor, entry.object_id) == (direction, str(technicien.pk))
    assert (entry.field, entry.old_value, entry.new_value) == ("", "", "")
    assert post_login(Client(), "technicien.test", PASSWORD).status_code == 302


@pytest.mark.parametrize("viewer", ["bureau", "direction"])
def test_the_office_sees_the_block_of_a_subcontractor_and_ends_it(
    request, clock, firm, login_client, viewer
):
    person = factories.subcontractor(firm, password=PASSWORD)
    user = request.getfixturevalue(viewer)
    client, path = login_client(user), f"/chantiers/sous-traitants/{person.pk}/"
    assert "Débloquer" not in _page(client.get(path))
    _pair(person.username)
    page = _page(client.get(path))
    assert BLOCKED in page and UNBLOCK in page
    page = _page(client.post(f"{path}debloquer/", follow=True))
    assert "Connexion débloquée" in page and UNBLOCK not in page
    entry = AuditEntry.objects.get(action="subcontractor.unlock")
    assert (entry.actor, entry.object_id) == (user, str(person.pk))
    assert post_login(Client(), person.username, PASSWORD).status_code == 302


def test_unblocking_twice_or_too_late_changes_nothing(clock, direction, technicien, login_client):
    client = login_client(direction)
    page = _page(client.post(f"/comptes/{technicien.pk}/debloquer/", follow=True))
    assert "Cette connexion n'est plus bloquée." in page
    assert not AuditEntry.objects.filter(action="account.unlock").exists()


def test_failures_below_the_limit_are_not_a_block(clock, direction, technicien, login_client):
    """Quatre essais faux ici et cinq ailleurs qui ne se cumulent pas au-delà des seuils."""
    _wrong("technicien.test", times=4)
    _wrong("technicien.test", times=4, origin=ELSEWHERE)
    page = _page(login_client(direction).get(f"/comptes/{technicien.pk}/"))
    assert "Débloquer" not in page and "bloquée" not in page


def test_an_address_blocked_by_other_accounts_is_not_shown_as_a_blocked_account(
    clock, direction, technicien, login_client
):
    _address("technicien.test")
    page = _page(login_client(direction).get(f"/comptes/{technicien.pk}/"))
    assert "Débloquer" not in page


def test_a_deactivated_account_shows_no_block(clock, direction, technicien, login_client):
    """Il ne peut pas se connecter, bloqué ou non : rien à débloquer."""
    _pair("technicien.test")
    technicien.is_active = False
    technicien.save(update_fields=["is_active"])
    page = _page(login_client(direction).get(f"/comptes/{technicien.pk}/"))
    assert "Débloquer" not in page


@pytest.mark.parametrize("viewer", ["bureau", "technicien", "technicien_b"])
def test_only_the_direction_unblocks_an_employee(request, clock, technicien, login_client, viewer):
    _pair("technicien.test")
    client = login_client(request.getfixturevalue(viewer))
    assert client.post(f"/comptes/{technicien.pk}/debloquer/").status_code == 403
    assert post_login(Client(), "technicien.test", PASSWORD).status_code == 429
    assert not AuditEntry.objects.filter(action="account.unlock").exists()


@pytest.mark.parametrize("viewer", ["technicien", "autre sous-traitant"])
def test_the_field_and_subcontractors_unblock_nobody(clock, firm, technicien, login_client, viewer):
    person = factories.subcontractor(firm, password=PASSWORD)
    _pair(person.username)
    user = (
        technicien if viewer == "technicien" else factories.subcontractor(firm, password=PASSWORD)
    )
    client = login_client(user)
    path = f"/chantiers/sous-traitants/{person.pk}/debloquer/"
    assert client.post(path).status_code == 403
    assert not AuditEntry.objects.filter(action="subcontractor.unlock").exists()


def test_each_unblocking_address_knows_only_its_own_accounts(
    clock, direction, technicien, firm, login_client
):
    """Un employé ne se débloque pas par la page du bureau, ni un sous-traitant par « Comptes »."""
    person, client = factories.subcontractor(firm, password=PASSWORD), login_client(direction)
    _pair("technicien.test")
    _pair(person.username)
    office = client.post(f"/chantiers/sous-traitants/{technicien.pk}/debloquer/")
    accounts = client.post(f"/comptes/{person.pk}/debloquer/")
    assert (office.status_code, accounts.status_code) == (404, 404)
    assert client.get(f"/comptes/{technicien.pk}/debloquer/").status_code == 405
    for username in ("technicien.test", person.username):
        assert post_login(Client(), username, PASSWORD).status_code == 429
