"""Jetons de bexio (research.md R4 à R6, revue RV4 et RV6) : scellés, renouvelés une fois."""

import threading
import time
from datetime import timedelta

import pytest
from django.db import connection as db_connection
from django.utils import timezone

from apps.bexio import connection as bexio_connection
from apps.bexio.client import BexioError
from apps.bexio.models import Connection, ConnectionState, Problem
from apps.core import sealing
from apps.core.models import AuditEntry
from tests.bexio.helpers import connect, expire

pytestmark = pytest.mark.django_db
TOKEN_PATH = "/realms/bexio/protocol/openid-connect/token"
PREVIOUS_SECRET = "ancienne-cle-de-test-bexio-" + "o" * 40


def api(conn):
    return bexio_connection.Api(Connection.objects.get(pk=conn.pk))


def plain_tokens(fake):
    return fake.access | fake.refresh


def test_connect_keeps_the_tokens_sealed_and_journals_without_them(bexio_on, bexio_fake, direction):
    conn = connect(bexio_fake, direction)
    assert conn.state == ConnectionState.CONNECTED
    assert (conn.company_id, conn.bexio_user_id) == (7, 3)
    stored = Connection.objects.values_list("access_token", "refresh_token").get()
    for token in plain_tokens(bexio_fake):
        assert all(token not in value for value in stored)
        for entry in AuditEntry.objects.values_list("old_value", "new_value", "field"):
            assert all(token not in str(value) for value in entry)
    assert AuditEntry.objects.filter(action="bexio.connect").count() == 1


def test_missing_scopes_refuse_the_connection(bexio_on, bexio_fake, direction):
    bexio_fake.scope = "openid offline_access contact_edit"
    with pytest.raises(bexio_connection.MissingScopes):
        connect(bexio_fake, direction)
    assert not Connection.objects.exists()


def test_fresh_token_is_used_without_renewing(bexio_on, bexio_fake, direction):
    conn = connect(bexio_fake, direction)
    count = len(bexio_fake.seen(TOKEN_PATH))
    assert api(conn).get("/3.0/users/me")["id"] == 3
    assert len(bexio_fake.seen(TOKEN_PATH)) == count


def test_expiring_token_is_renewed_and_old_refresh_kept_when_none_comes(
    bexio_on, bexio_fake, direction
):
    conn = expire(connect(bexio_fake, direction))
    refresh_before = conn.refresh_token
    bexio_fake.give_refresh = False
    assert api(conn).get("/3.0/users/me")["id"] == 3
    after = Connection.objects.get()
    assert after.refresh_token == refresh_before
    assert after.access_expires_at > timezone.now() + timedelta(minutes=30)


def test_refused_renewal_means_connection_to_renew(bexio_on, bexio_fake, direction):
    conn = expire(connect(bexio_fake, direction))
    bexio_fake.refresh.clear()
    with pytest.raises(BexioError) as caught:
        api(conn).get("/3.0/users/me")
    assert caught.value.kind == Problem.RENEW
    after = Connection.objects.get()
    assert (after.state, after.access_token, after.refresh_token) == ("renew", "", "")
    assert AuditEntry.objects.filter(action="bexio.renew").count() == 1


def test_one_new_try_after_a_401_then_renew(bexio_on, bexio_fake, direction):
    conn = connect(bexio_fake, direction)
    bexio_fake.access.clear()  # jeton refusé : un renouvellement, puis la demande repart
    assert api(conn).get("/3.0/users/me")["id"] == 3
    bexio_fake.mode = "unauthorized"
    with pytest.raises(BexioError) as caught:
        api(Connection.objects.get()).get("/3.0/users/me")
    assert caught.value.kind == Problem.RENEW
    assert Connection.objects.get().state == ConnectionState.RENEW


def test_429_pauses_every_process_without_insisting(bexio_on, bexio_fake, direction):
    conn = connect(bexio_fake, direction)
    bexio_fake.mode = "rate_limited"
    with pytest.raises(BexioError) as caught:
        api(conn).get("/3.0/users/me")
    assert caught.value.kind == Problem.RATE_LIMITED
    assert "Réessayez après" in caught.value.message
    paused = Connection.objects.get().paused_until
    assert paused > timezone.now() + timedelta(seconds=100)
    bexio_fake.mode = ""
    count = len(bexio_fake.requests)
    with pytest.raises(BexioError):
        api(conn).get("/3.0/users/me")
    assert len(bexio_fake.requests) == count
    assert Connection.objects.get().last_problem == Problem.RATE_LIMITED


def test_old_key_still_reads_and_reseals(bexio_on, bexio_fake, direction, settings):
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = PREVIOUS_SECRET, []
    conn = connect(bexio_fake, direction)
    settings.SECRET_KEY = "nouvelle-cle-bexio-" + "n" * 40
    settings.SECRET_KEY_FALLBACKS = [PREVIOUS_SECRET]
    assert api(conn).get("/3.0/users/me")["id"] == 3
    settings.SECRET_KEY_FALLBACKS = []
    sealing.unseal(bexio_connection.TOKEN_LABEL, Connection.objects.get().access_token)


def test_lost_key_means_connection_to_renew(bexio_on, bexio_fake, direction, settings):
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = PREVIOUS_SECRET, []
    conn = connect(bexio_fake, direction)
    settings.SECRET_KEY = "nouvelle-cle-bexio-" + "n" * 40
    with pytest.raises(BexioError) as caught:
        api(conn).get("/3.0/users/me")
    assert caught.value.kind == Problem.RENEW
    assert Connection.objects.get().state == ConnectionState.RENEW


@pytest.mark.parametrize("mode", ["", "down"])
def test_disconnect_erases_the_tokens_even_if_revoking_fails(bexio_on, bexio_fake, direction, mode):
    connect(bexio_fake, direction)
    bexio_fake.mode = mode
    bexio_connection.disconnect(direction)
    assert not Connection.objects.exists()
    assert len(bexio_fake.revoked) == (0 if mode else 1)
    assert AuditEntry.objects.filter(action="bexio.disconnect").count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_processes_renew_only_once(bexio_on, bexio_fake, direction):
    conn = expire(connect(bexio_fake, direction))
    before = len(bexio_fake.seen(TOKEN_PATH))
    errors = []
    start = threading.Barrier(2)

    def gesture():
        try:
            start.wait()
            bexio_connection.Api(Connection.objects.get(pk=conn.pk)).get("/3.0/users/me")
        except Exception as error:  # noqa: BLE001
            errors.append(error)
        finally:
            db_connection.close()

    threads = [threading.Thread(target=gesture) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert len(bexio_fake.seen(TOKEN_PATH)) == before + 1


@pytest.mark.parametrize(
    "token",
    ["canari\r\nX: 1", "canari jeton", "canari" + "x" * 9000, "canari\u00e9", 12345],
    ids=["retour-ligne", "espace", "trop-long", "non-ascii", "nombre"],
)
def test_a_malformed_token_is_refused_and_never_written(
    bexio_on, bexio_fake, direction, caplog, token
):
    """Un jeton qui ne tient pas dans un en-tête (retour à la ligne, espace, non ASCII, plus de
    8 Kio, autre chose qu'un texte) : réponse illisible, rien de relié, jamais écrit (C5)."""
    bexio_fake.bad_access = token
    with pytest.raises(BexioError) as caught:
        connect(bexio_fake, direction)
    assert caught.value.kind == Problem.UNREADABLE
    assert not Connection.objects.exists()
    assert "canari" not in caplog.text
    assert len(bexio_fake.revoked) == 1  # le jeton de rafraîchissement reçu est révoqué


def _lock_waiters() -> int:
    with db_connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE wait_event_type = 'Lock' AND datname = current_database()"
        )
        return cursor.fetchone()[0]


@pytest.mark.django_db(transaction=True)
def test_disconnect_during_a_renewal_revokes_the_token_that_survives(
    bexio_on, bexio_fake, direction, monkeypatch
):
    """« Déconnecter » pendant un renouvellement : la déconnexion attend la fin du renouvellement
    et révoque le jeton qui en sort ; aucun jeton valable ne reste chez bexio (C7)."""
    conn = expire(connect(bexio_fake, direction))
    exchanged, release = threading.Event(), threading.Event()

    def held(method, url, **kwargs):
        reply = bexio_fake(method, url, **kwargs)
        if url.endswith(TOKEN_PATH) and b"refresh_token" in (kwargs.get("body") or b""):
            exchanged.set()  # bexio a déjà remplacé le jeton ; Fildeau ne l'a pas encore gardé
            release.wait(10)
        return reply

    monkeypatch.setattr("apps.bexio.client.transport", held)
    errors = []

    def run(target):
        try:
            target()
        except Exception as error:  # noqa: BLE001
            errors.append(error)
        finally:
            db_connection.close()

    renewal = threading.Thread(
        target=run,
        args=(
            lambda: bexio_connection.Api(Connection.objects.get(pk=conn.pk)).get("/3.0/users/me"),
        ),
    )
    renewal.start()
    assert exchanged.wait(10)
    leaving = threading.Thread(target=run, args=(lambda: bexio_connection.disconnect(direction),))
    leaving.start()
    deadline = time.monotonic() + 10
    while _lock_waiters() == 0 and time.monotonic() < deadline:
        time.sleep(0.05)
    release.set()
    renewal.join(10)
    leaving.join(10)
    assert errors == []
    assert not Connection.objects.exists()
    assert bexio_fake.refresh == set()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("before", ["aucune", "a-renouveler"])
def test_two_links_at_once_keep_the_first_and_revoke_the_second(
    bexio_on, bexio_fake, direction, monkeypatch, before
):
    """Deux retours de bexio au même moment : le premier relie le compte ; le second, arrivé
    pendant que le premier écrivait, est « déjà relié », ses jetons révoqués, et ne remplace
    jamais le premier, qu'il y ait eu avant une connexion à renouveler ou aucune (revue GStack
    des corrections de sécurité, C7)."""
    if before == "a-renouveler":
        bexio_connection._mark_renew(connect(bexio_fake, direction).pk)
    writing, release = threading.Event(), threading.Event()
    real_record, held = bexio_connection.record, []

    def record(action, **kwargs):
        if action == "bexio.connect" and not held:
            held.append(action)
            writing.set()  # le premier a écrit sa connexion, pas encore validée
            release.wait(10)
        return real_record(action, **kwargs)

    monkeypatch.setattr(bexio_connection, "record", record)
    kept, errors = [], []

    def run():
        try:
            kept.append(connect(bexio_fake, direction))
        except Exception as error:  # noqa: BLE001
            errors.append(error)
        finally:
            db_connection.close()

    first = threading.Thread(target=run)
    first.start()
    assert writing.wait(10)
    second = threading.Thread(target=run)
    second.start()
    deadline = time.monotonic() + 10
    while _lock_waiters() == 0 and time.monotonic() < deadline:
        time.sleep(0.05)
    release.set()
    first.join(10)
    second.join(10)
    assert [type(error) for error in errors] == [bexio_connection.AlreadyConnected]
    connection = Connection.objects.get()
    assert connection.pk == kept[0].pk
    refresh, _stale = sealing.unseal(bexio_connection.TOKEN_LABEL, connection.refresh_token)
    assert refresh in bexio_fake.refresh
    assert len(bexio_fake.revoked) == 1
    assert bexio_fake.revoked[0] != refresh
