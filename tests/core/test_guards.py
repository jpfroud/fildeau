"""Garde-fous contre la remise à zéro d'un environnement aux données réelles (FR-018)."""

import io
import json

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.db.migrations.loader import MigrationLoader

from apps.core.guards import backwards_steps, data_protected

pytestmark = pytest.mark.django_db


@pytest.fixture
def protected(monkeypatch):
    monkeypatch.setenv("FILDEAU_DATA_PROTECTED", "1")


@pytest.fixture
def unprotected(monkeypatch):
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)


def _run(*args) -> str:
    out = io.StringIO()
    call_command(*args, stdout=out, stderr=io.StringIO())
    return out.getvalue()


@pytest.mark.parametrize(
    ("value", "expected"),
    # Une valeur inattendue protège (échec fermé).
    [("1", True), (" 1 ", True), ("0", False), ("", False), ("true", True), ("oui", True)],
)
def test_protection_flag(monkeypatch, value, expected):
    monkeypatch.setenv("FILDEAU_DATA_PROTECTED", value)
    assert data_protected() is expected


def test_flush_is_refused_when_protected(protected, technicien):
    with pytest.raises(CommandError, match="Refusé"):
        call_command("flush", "--no-input")
    assert get_user_model().objects.filter(pk=technicien.pk).exists()


@pytest.mark.django_db(transaction=True)
def test_flush_runs_on_a_local_database(unprotected, technicien):
    # Compte enregistré avant la remise à zéro, comme sur une base locale : la fiche d'employé
    # créée avec lui (lot F4) n'a plus de contrôle de clé en attente quand flush vide les tables.
    call_command("flush", "--no-input")
    assert not get_user_model().objects.exists()


def test_seed_demo_is_refused_when_protected(protected):
    with pytest.raises(CommandError, match="Refusé"):
        call_command("seed_demo")
    assert not get_user_model().objects.exists()


def test_seed_demo_creates_fictitious_accounts(unprotected, monkeypatch):
    monkeypatch.setenv("FILDEAU_DEMO_PASSWORD", "Demo-Fictif-2026!")
    _run("seed_demo")
    users = get_user_model().objects.all()
    # Trié en Python : l'ordre de la base dépend de sa collation.
    assert sorted(u.username for u in users) == [
        "bureau.demo",
        "direction.demo",
        "technicien.demo",
        "technicien2.demo",
    ]
    assert all(u.check_password("Demo-Fictif-2026!") for u in users)
    # Deux intervenants : une intervention à deux se planifie dans les tests E2E (CA-3).
    assert sorted(u.username for u in users if u.is_field_worker) == [
        "technicien.demo",
        "technicien2.demo",
    ]


def test_seed_demo_prints_a_generated_password_when_none_is_given(unprotected, monkeypatch):
    monkeypatch.delenv("FILDEAU_DEMO_PASSWORD", raising=False)
    output = _run("seed_demo")
    assert "Mot de passe fictif commun" in output


def test_loaddata_is_refused_when_protected(protected, tmp_path):
    fixture = tmp_path / "vide.json"
    fixture.write_text(json.dumps([]), encoding="utf-8")
    with pytest.raises(CommandError, match="Refusé"):
        call_command("loaddata", str(fixture))


def test_loaddata_runs_on_a_local_database(unprotected, tmp_path):
    fixture = tmp_path / "vide.json"
    fixture.write_text(json.dumps([]), encoding="utf-8")
    # Django avertit qu'un fichier vide ne contient rien : la commande a bien été exécutée.
    with pytest.warns(RuntimeWarning, match="No fixture data found"):
        call_command("loaddata", str(fixture), stdout=io.StringIO(), stderr=io.StringIO())


@pytest.mark.parametrize(("app", "target"), [("core", "zero"), ("accounts", "zero")])
def test_backward_migration_is_refused_when_protected(protected, app, target):
    with pytest.raises(CommandError, match="déferait des migrations"):
        call_command("migrate", app, target, "--plan")


def _latest(app: str) -> str:
    return MigrationLoader(connection).graph.leaf_nodes(app)[0][1]


def test_forward_migration_is_allowed_when_protected(protected):
    _run("migrate", "--plan")
    _run("migrate", "core", _latest("core"), "--plan")


def test_backward_migration_plan_runs_on_a_local_database(unprotected):
    assert "core.0001_initial" in _run("migrate", "core", "zero", "--plan")


def test_backwards_steps_lists_undone_migrations():
    undone = backwards_steps(connection, "core", "zero")
    # Les plus récentes d'abord, jusqu'à la première.
    assert undone == sorted(undone, reverse=True)
    assert undone[-1] == "core.0001_initial"
    assert "core.0002_sitesettings" in undone
    assert backwards_steps(connection, "core", "0001") == undone[:-1]
    assert backwards_steps(connection, "core", _latest("core")) == []
    assert backwards_steps(connection, "core", "9999") == []
