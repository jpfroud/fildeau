"""Comptes fictifs de la préproduction (spec 013, R8, FR-016, T027).

Un compte est fictif si son nom se termine par « .demo » : une seule règle, dans
apps/core/journeys.py, pour fictitious_check et les parcours essentiels. La commande ne
donne que des nombres, jamais un nom.
"""

import io
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.core import journeys

pytestmark = pytest.mark.django_db
ROOT = Path(__file__).resolve().parents[2]


def check() -> str:
    out = io.StringIO()
    call_command("fictitious_check", stdout=out, stderr=io.StringIO())
    return out.getvalue()


@pytest.fixture(autouse=True)
def fictitious_environment(monkeypatch):
    monkeypatch.delenv("FILDEAU_DATA_PROTECTED", raising=False)


def test_refused_on_real_data(monkeypatch, make_user):
    monkeypatch.setenv("FILDEAU_DATA_PROTECTED", "1")
    make_user("bureau.demo")
    with pytest.raises(CommandError, match="Refusé") as caught:
        check()
    assert caught.value.returncode == 2


def test_fictitious_accounts_only(make_user):
    make_user("bureau.demo")
    make_user("technicien.demo", role="technicien")
    assert check() == "comptes=2 non_fictifs=0\n"


@pytest.mark.parametrize("username", ["jean", "bureau.demo.ch", "demo", "jean-demo"])
def test_other_accounts_are_counted_never_named(make_user, username):
    make_user("bureau.demo")
    make_user(username)
    out = io.StringIO()
    with pytest.raises(CommandError) as caught:
        call_command("fictitious_check", stdout=out, stderr=io.StringIO())
    assert caught.value.returncode == 2
    assert out.getvalue() == "comptes=2 non_fictifs=1\n"
    assert str(caught.value) == (
        "1 compte(s) non fictif(s) : la préproduction ne contient que des comptes en .demo."
    )


def test_no_account_at_all():
    assert check() == "comptes=0 non_fictifs=0\n"


def test_rule_lives_in_one_place(make_user):
    make_user("bureau.demo")
    make_user("jean")
    assert journeys.account_counts() == (2, 1)
    assert journeys.is_fictitious("bureau.demo")
    assert not journeys.is_fictitious("jean")


def seed_commands() -> list[str]:
    return sorted(path.stem for path in ROOT.glob("apps/*/management/commands/seed_demo*.py"))


def test_every_seed_command_creates_only_fictitious_accounts(monkeypatch, settings, tmp_path):
    """Chaque commande seed_demo* de apps/ (seed_demo_worksites, seed_demo_hours et
    seed_demo_fleet comprises)."""
    settings.MEDIA_ROOT = tmp_path / "media"
    monkeypatch.setenv("FILDEAU_DEMO_PASSWORD", "Demo-Fictif-2026!")
    commands = seed_commands()
    expected = {"seed_demo", "seed_demo_staff", "seed_demo_planning", "seed_demo_worksites"}
    assert expected | {"seed_demo_hours", "seed_demo_fleet"} <= set(commands)
    # seed_demo d'abord : les autres s'appuient sur ses comptes.
    for command in ["seed_demo", *[name for name in commands if name != "seed_demo"]]:
        call_command(command, stdout=io.StringIO(), stderr=io.StringIO())
    usernames = list(get_user_model().objects.values_list("username", flat=True))
    assert usernames
    assert all(name.endswith(".demo") for name in usernames)
    assert check() == f"comptes={len(usernames)} non_fictifs=0\n"
