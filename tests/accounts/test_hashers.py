"""Calcul des mots de passe, un à la fois par processus (D-880, TM-165)."""

import threading
import time

import pytest
from axes.models import AccessAttempt
from django.contrib.auth.hashers import Argon2PasswordHasher, check_password, make_password

from apps.accounts import hashers
from apps.core.models import AuditEntry
from tests.conftest import PASSWORD, post_login

NEW_PASSWORD = "Nouveau-Siphon-2027!"
# Le calcul de l'application, pas le calcul rapide des essais (D-873) : c'est lui qu'on vérifie ici.
pytestmark = pytest.mark.usefixtures("real_password_hashing")


@pytest.fixture
def busy(monkeypatch):
    """Un autre calcul occupe la place ; l'attente est courte."""
    monkeypatch.setattr(hashers, "MAX_WAIT_SECONDS", 0.05)
    with hashers._turn():
        yield


def test_the_strength_and_the_writing_are_those_of_django():
    ours, django = hashers.OneAtATimeArgon2PasswordHasher, Argon2PasswordHasher
    for name in ("algorithm", "time_cost", "memory_cost", "parallelism"):
        assert getattr(ours, name) == getattr(django, name)
    written = make_password(PASSWORD)
    assert django().verify(PASSWORD, written)
    assert check_password(PASSWORD, django().encode(PASSWORD, django().salt()))


@pytest.mark.parametrize("name", ["encode", "verify"])
def test_calculations_pass_one_after_the_other(monkeypatch, name):
    running, most, lock = 0, 0, threading.Lock()

    def slow(self, *args):
        nonlocal running, most
        with lock:
            running += 1
            most = max(most, running)
        time.sleep(0.02)
        with lock:
            running -= 1
        return True

    monkeypatch.setattr(Argon2PasswordHasher, name, slow)
    hasher = hashers.OneAtATimeArgon2PasswordHasher()
    threads = [threading.Thread(target=getattr(hasher, name), args=("a", "b")) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert most == 1


def test_an_error_gives_the_place_back(monkeypatch):
    def broken(self, *args):
        raise ValueError

    monkeypatch.setattr(Argon2PasswordHasher, "encode", broken)
    for _ in range(2):
        with pytest.raises(ValueError):
            hashers.OneAtATimeArgon2PasswordHasher().encode("a", "b")


@pytest.mark.django_db
@pytest.mark.parametrize("username", ["technicien.test", "inconnu.test"])
def test_a_busy_login_says_to_try_again_and_counts_nothing(client, technicien, busy, username):
    response = post_login(client, username, PASSWORD)
    assert response.status_code == 503
    assert response["Retry-After"] == "10"
    page = response.content.decode()
    assert "réessayez dans une minute" in page and 'href="/connexion/"' in page
    assert not AccessAttempt.objects.exists()
    assert not AuditEntry.objects.exists()


@pytest.mark.django_db
def test_a_busy_password_change_changes_and_counts_nothing(technicien, login_client, busy):
    response = login_client(technicien).post(
        "/mot-de-passe/",
        {"old_password": "faux", "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
    )
    assert response.status_code == 503
    assert '<section class="card' in response.content.decode()  # dans un cadre, comme les autres
    technicien.refresh_from_db()
    assert technicien.password_failures == 0


@pytest.mark.django_db
def test_the_login_works_again_afterwards(client, technicien):
    assert post_login(client, "technicien.test", PASSWORD).status_code == 302
